import hashlib
import os
import re
import socket
import subprocess
import time
from urllib.parse import urldefrag, urlparse

import yaml
from bs4 import BeautifulSoup
from langchain_ollama import OllamaEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from mcp.server.fastmcp import FastMCP
from pymilvus import MilvusClient

mcp = FastMCP("RationBenefitsServer")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CRAWLER_CONFIG_DIR = os.path.join(BASE_DIR, "crawler_config")
CRAWLER_CONFIG_PATH = os.path.join(CRAWLER_CONFIG_DIR, "crawl-config.yml")
MILVUS_COMPOSE_PATH = os.path.join(BASE_DIR, "docker-compose.milvus.yml")
MILVUS_HOST = os.getenv("MILVUS_HOST", "127.0.0.1")
MILVUS_PORT = int(os.getenv("MILVUS_PORT", "19530"))
CRAWLER_IMAGE = os.getenv("CRAWLER_IMAGE", "docker.elastic.co/integrations/crawler:latest")
CRAWLER_TIMEOUT_SECONDS = int(os.getenv("CRAWLER_TIMEOUT_SECONDS", "180"))
MILVUS_STARTUP_TIMEOUT_SECONDS = int(os.getenv("MILVUS_STARTUP_TIMEOUT_SECONDS", "90"))


def _run_command(cmd: list[str], timeout: int | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=True)


def _is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1)
        return sock.connect_ex((host, port)) == 0


def _wait_for_milvus_ready(timeout_seconds: int) -> bool:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if _is_port_open(MILVUS_HOST, MILVUS_PORT):
            return True
        time.sleep(2)
    return False


def _ensure_milvus_running() -> None:
    if _is_port_open(MILVUS_HOST, MILVUS_PORT):
        return

    try:
        _run_command(["docker", "compose", "-f", MILVUS_COMPOSE_PATH, "up", "-d"], timeout=120)
    except FileNotFoundError as exc:
        raise RuntimeError("Docker CLI is not installed or not available in PATH.") from exc
    except subprocess.CalledProcessError as exc:
        details = (exc.stderr or exc.stdout or "").strip()
        raise RuntimeError(f"Failed to start Milvus Docker stack: {details}") from exc

    if not _wait_for_milvus_ready(MILVUS_STARTUP_TIMEOUT_SECONDS):
        raise RuntimeError(
            "Milvus Docker stack started but port 19530 never became ready. "
            "Check `docker compose -f docker-compose.milvus.yml logs`."
        )


def _normalize_crawl_target(raw_url: str) -> tuple[str, str]:
    cleaned_url = urldefrag(raw_url.strip()).url
    parsed = urlparse(cleaned_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("URL must be an absolute http or https URL.")

    domain_url = f"{parsed.scheme}://{parsed.netloc}"
    if parsed.path in ("", "/") and not parsed.params and not parsed.query:
        seed_url = domain_url
    else:
        seed_url = cleaned_url

    return domain_url, seed_url


def _write_crawler_config(url: str) -> None:
    domain_url, seed_url = _normalize_crawl_target(url)
    os.makedirs(CRAWLER_CONFIG_DIR, exist_ok=True)

    domain_config: dict[str, object] = {"url": domain_url}
    if seed_url != domain_url:
        domain_config["seed_urls"] = [seed_url]

    config = {
        "output_sink": "console",
        "max_crawl_depth": 1,
        "domains": [domain_config],
    }

    with open(CRAWLER_CONFIG_PATH, "w", encoding="utf-8") as handle:
        yaml.safe_dump(config, handle, sort_keys=False)


def _run_elastic_crawler() -> str:
    cmd = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{CRAWLER_CONFIG_DIR}:/config",
        CRAWLER_IMAGE,
        "jruby",
        "bin/crawler",
        "crawl",
        "/config/crawl-config.yml",
    ]

    try:
        result = _run_command(cmd, timeout=CRAWLER_TIMEOUT_SECONDS)
    except FileNotFoundError as exc:
        raise RuntimeError("Docker CLI is not installed or not available in PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Elastic crawler Docker run timed out.") from exc
    except subprocess.CalledProcessError as exc:
        details = (exc.stderr or exc.stdout or "").strip()
        raise RuntimeError(f"Elastic crawler failed: {details}") from exc

    return result.stdout


def _extract_crawled_text(crawler_output: str) -> str:
    soup = BeautifulSoup(crawler_output, "html.parser")
    for element in soup(["script", "style", "noscript"]):
        element.extract()

    text = soup.get_text(separator="\n")
    lines = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("[") and "] [crawl:" in line:
            continue
        if line.startswith("---- Crawl Stats ----"):
            continue
        if re.match(r"^- [A-Za-z]", line):
            continue
        if re.match(r"^# [0-9a-f]{24}, https?://", line):
            continue
        lines.append(line)
    return "\n".join(line for line in lines if line)


def _collection_name_for_url(url: str) -> str:
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]
    return f"crawled_website_{digest}"


def _milvus_uri() -> str:
    return f"http://{MILVUS_HOST}:{MILVUS_PORT}"


@mcp.tool()
def check_ration_eligibility(state: str, annual_income: float, family_size: int) -> str:
    """
    Checks the eligibility for food rations under the Public Distribution System (PDS).
    """
    if annual_income < 100000:
        card_type = "AAY (Antyodaya Anna Yojana)"
        quota = "35 kg of foodgrains per family per month (Rice at Rs 3/kg, Wheat at Rs 2/kg, Coarse grains at Rs 1/kg)."
        eligibility = "Eligible for the highest level of subsidy."
    elif annual_income < 250000:
        card_type = "PHH (Priority Household)"
        quota = f"{family_size * 5} kg of foodgrains per month (5 kg per person)."
        eligibility = "Eligible for standard subsidized ration."
    else:
        card_type = "APL (Above Poverty Line) / None"
        quota = "No subsidized quota available or highly limited state-specific quota."
        eligibility = "Not eligible for major central subsidies, subject to specific state rules."

    return (
        f"Based on the provided details for {state}:\n"
        f"Card Category: {card_type}\n"
        f"Eligibility: {eligibility}\n"
        f"Entitlement Quota: {quota}"
    )


@mcp.tool()
def get_government_benefits(category: str, state: str) -> str:
    """
    Retrieves information about available government benefits and schemes based on user category.
    """
    category = category.lower()
    schemes = []

    if category == "farmer":
        schemes.append("- PM-KISAN: Rs. 6000 per year direct income support.")
        schemes.append("- PM Fasal Bima Yojana: Crop insurance scheme.")
    elif category == "widow":
        schemes.append("- Indira Gandhi National Widow Pension Scheme (IGNWPS): Monthly pension.")
    elif category == "senior_citizen":
        schemes.append("- Indira Gandhi National Old Age Pension Scheme (IGNOAPS): Monthly pension for individuals above 60 years below poverty line.")
    elif category == "student":
        schemes.append("- Post Matric Scholarships Scheme for Minorities.")
        schemes.append("- National Means cum Merit Scholarship.")
    else:
        schemes.append(f"- State specific general welfare schemes in {state}.")
        schemes.append("- PM Jan Dhan Yojana: Financial inclusion program for basic savings accounts.")

    schemes.append("- Ayushman Bharat PM-JAY: Health insurance cover of Rs. 5 lakhs per family per year for secondary and tertiary care hospitalization.")
    return f"Available Government Benefits for {category.title()} in {state}:\n" + "\n".join(schemes)


@mcp.tool()
def crawl_and_search_website(url: str, query: str) -> str:
    """
    Crawls a website through Elastic's Docker image and searches the crawled text via Milvus.
    """
    try:
        _ensure_milvus_running()
        _write_crawler_config(url)
        crawler_output = _run_elastic_crawler()
    except Exception as exc:
        return str(exc)

    text = _extract_crawled_text(crawler_output)
    if not text:
        return (
            "Crawler finished but no page text was extracted. "
            "Check the target URL and crawler logs."
        )

    text_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
    docs = text_splitter.create_documents([text], metadatas=[{"source": url}])

    try:
        embeddings = OllamaEmbeddings(model="qwen3-embedding:latest")
        collection_name = _collection_name_for_url(url)
        milvus = MilvusClient(uri=_milvus_uri())

        if milvus.has_collection(collection_name=collection_name):
            milvus.drop_collection(collection_name=collection_name)

        first_vector = embeddings.embed_query(docs[0].page_content)
        milvus.create_collection(
            collection_name=collection_name,
            dimension=len(first_vector),
            consistency_level="Strong",
        )

        rows = []
        for index, doc in enumerate(docs, start=1):
            rows.append(
                {
                    "id": index,
                    "vector": embeddings.embed_query(doc.page_content),
                    "text": doc.page_content,
                    "source": doc.metadata.get("source", url),
                }
            )

        milvus.insert(collection_name=collection_name, data=rows)
        milvus.load_collection(collection_name=collection_name)
        results = milvus.search(
            collection_name=collection_name,
            data=[embeddings.embed_query(query)],
            limit=3,
            output_fields=["text", "source"],
        )
    except Exception as exc:
        return f"Milvus indexing/search failed: {exc}"

    hits = results[0] if results else []
    if not hits:
        return "No relevant information found."

    snippets = [hit["entity"]["text"] for hit in hits if hit.get("entity", {}).get("text")]
    if not snippets:
        return "No relevant information found."

    return f"Source: {url}\n\nRelevant Information Found:\n" + "\n---\n".join(snippets)


if __name__ == "__main__":
    mcp.run()
