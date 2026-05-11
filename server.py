import os
import subprocess
import yaml
from bs4 import BeautifulSoup
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_milvus import Milvus
from langchain_ollama import OllamaEmbeddings
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("RationBenefitsServer")

@mcp.tool()
def check_ration_eligibility(state: str, annual_income: float, family_size: int) -> str:
    """
    Checks the eligibility for food rations under the Public Distribution System (PDS).
    
    Args:
        state: The Indian state the user resides in (e.g., 'Maharashtra', 'UP').
        annual_income: The annual family income in INR.
        family_size: The number of members in the family.
        
    Returns:
        A string describing the eligibility criteria and the quota of food grains the family is entitled to.
    """
    # Mock logic based on general PDS guidelines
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
    
    Args:
        category: The category of the user, e.g., 'farmer', 'widow', 'student', 'senior_citizen'.
        state: The Indian state the user resides in.
        
    Returns:
        A string listing the applicable government schemes and a brief description.
    """
    category = category.lower()
    schemes = []
    
    # Generic mocked responses for various categories
    if category == 'farmer':
        schemes.append("- PM-KISAN: Rs. 6000 per year direct income support.")
        schemes.append("- PM Fasal Bima Yojana: Crop insurance scheme.")
    elif category == 'widow':
        schemes.append("- Indira Gandhi National Widow Pension Scheme (IGNWPS): Monthly pension.")
    elif category == 'senior_citizen':
        schemes.append("- Indira Gandhi National Old Age Pension Scheme (IGNOAPS): Monthly pension for individuals above 60 years below poverty line.")
    elif category == 'student':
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
    Crawls a given URL using Elastic Web Crawler, extracts the text, embeds it,
    and searches for the given query to return relevant information.
    
    Args:
        url: The website URL to crawl and search.
        query: The question or topic to search for within the crawled content.
    """
    # 1. Prepare crawler config
    config_dir = os.path.abspath("./crawler_config")
    os.makedirs(config_dir, exist_ok=True)
    config_path = os.path.join(config_dir, "crawl-config.yml")
    
    config = {
        "output_sink": "console",
        "domains": [
            {"url": url}
        ]
    }
    with open(config_path, "w") as f:
        yaml.dump(config, f)
        
    # 2. Run crawler
    cmd = [
        "docker", "run", "--rm", 
        "-v", f"{config_dir}:/config", 
        "docker.elastic.co/integrations/crawler:latest", 
        "jruby", "bin/crawler", "crawl", "/config/crawl-config.yml"
    ]
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        output = result.stdout
    except subprocess.CalledProcessError as e:
        return f"Error running crawler: {e.stderr}"
        
    # 3. Extract HTML from console output
    soup = BeautifulSoup(output, "html.parser")
    # Clean up scripts and styles
    for script in soup(["script", "style"]):
        script.extract()
    text = soup.get_text(separator="\\n")
    
    # Clean up empty lines
    lines = (line.strip() for line in text.splitlines())
    chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
    text = '\\n'.join(chunk for chunk in chunks if chunk)
    
    if not text:
        return "No text could be extracted from the provided URL."
        
    # 4. Split and embed
    text_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
    docs = text_splitter.create_documents([text])
    
    embeddings = OllamaEmbeddings(model="qwen3-embedding:latest")
    
    vectorstore = Milvus.from_documents(
        docs, 
        embeddings, 
        connection_args={"host": "127.0.0.1", "port": "19530"},
        collection_name="crawled_website_data",
        drop_old=True
    )
    
    # 5. Search
    retriever = vectorstore.as_retriever(search_kwargs={"k": 3})
    relevant_docs = retriever.invoke(query)
    
    if not relevant_docs:
        return "No relevant information found."
        
    # 6. Format result
    snippets = [doc.page_content for doc in relevant_docs]
    header = f"Source: {url}\n\nRelevant Information Found:\n"
    return header + "\n---\n".join(snippets)

if __name__ == "__main__":
    # Runs the server over stdio, which is what MultiServerMCPClient uses
    mcp.run()
