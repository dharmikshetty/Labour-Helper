document.addEventListener('DOMContentLoaded', () => {
    const chatForm = document.getElementById('chatForm');
    const textInput = document.getElementById('textInput');
    const micBtn = document.getElementById('micBtn');
    const messageList = document.getElementById('messageList');
    const uploadStatus = document.getElementById('uploadStatus');
    const chatWindow = document.getElementById('chatWindow');
    const audioPlayer = document.getElementById('audioPlayer');

    // Scroll to bottom helper
    const scrollToBottom = () => {
        chatWindow.scrollTop = chatWindow.scrollHeight;
    };

    // Add a message to the UI
    const addMessage = (content, sender) => {
        const msgDiv = document.createElement('div');
        msgDiv.className = `message ${sender}`;
        
        const contentDiv = document.createElement('div');
        contentDiv.className = 'message-content';
        contentDiv.textContent = content;
        
        msgDiv.appendChild(contentDiv);
        messageList.appendChild(msgDiv);
        scrollToBottom();
    };

    // Show loading indicator
    const showLoading = () => {
        const typingDiv = document.createElement('div');
        typingDiv.className = 'message assistant typing-msg';
        typingDiv.id = 'typingIndicator';
        
        const indicator = document.createElement('div');
        indicator.className = 'typing-indicator';
        indicator.innerHTML = '<div class="typing-dot"></div><div class="typing-dot"></div><div class="typing-dot"></div>';
        
        typingDiv.appendChild(indicator);
        messageList.appendChild(typingDiv);
        scrollToBottom();
    };

    // Remove loading indicator
    const hideLoading = () => {
        const typing = document.getElementById('typingIndicator');
        if (typing) {
            typing.remove();
        }
    };

    // MediaRecorder setup
    let mediaRecorder;
    let audioChunks = [];
    let isRecording = false;

    micBtn.addEventListener('click', async () => {
        if (!isRecording) {
            try {
                const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
                mediaRecorder = new MediaRecorder(stream);
                
                mediaRecorder.ondataavailable = event => {
                    if (event.data.size > 0) audioChunks.push(event.data);
                };
                
                mediaRecorder.onstop = async () => {
                    const audioBlob = new Blob(audioChunks, { type: 'audio/wav' });
                    audioChunks = [];
                    
                    showLoading();
                    const formData = new FormData();
                    formData.append('audio', audioBlob, 'recording.wav');
                    
                    try {
                        const response = await fetch('/chat', { method: 'POST', body: formData });
                        const data = await response.json();
                        
                        if (response.ok) {
                            hideLoading();
                            addMessage(`[Sent Voice Message]`, 'user');
                            addMessage(data.text_response, 'assistant');
                            if (data.audio_url) {
                                audioPlayer.src = `${data.audio_url}?t=${new Date().getTime()}`;
                                audioPlayer.play().catch(e => console.error("Error playing audio:", e));
                            }
                        } else {
                            hideLoading();
                            addMessage(`Error: ${data.detail || 'Something went wrong.'}`, 'assistant');
                        }
                    } catch (err) {
                        hideLoading();
                        addMessage(`Connection Error.`, 'assistant');
                        console.error(err);
                    }
                };

                mediaRecorder.start();
                isRecording = true;
                micBtn.classList.add('recording');
                uploadStatus.textContent = "Recording... Click mic again to stop & send.";
                
            } catch (err) {
                console.error("Microphone error:", err);
                uploadStatus.textContent = "Microphone access denied.";
            }
        } else {
            mediaRecorder.stop();
            mediaRecorder.stream.getTracks().forEach(track => track.stop());
            isRecording = false;
            micBtn.classList.remove('recording');
            uploadStatus.textContent = "";
        }
    });

    // Handle form submission (Text only)
    chatForm.addEventListener('submit', async (e) => {
        e.preventDefault();

        const text = textInput.value.trim();
        if (!text) return;

        // Optimistic UI update
        addMessage(text, 'user');
        
        // Clear inputs
        textInput.value = '';
        uploadStatus.textContent = '';

        showLoading();

        try {
            const formData = new FormData();
            formData.append('text', text);

            // POST to FastAPI
            const response = await fetch('/chat', {
                method: 'POST',
                body: formData
            });

            const data = await response.json();
            
            if (response.ok) {
                hideLoading();
                addMessage(data.text_response, 'assistant');
                
                // Play audio if available
                if (data.audio_url) {
                    audioPlayer.src = `${data.audio_url}?t=${new Date().getTime()}`; // cache buster
                    audioPlayer.play().catch(e => console.error("Error playing audio:", e));
                }
            } else {
                hideLoading();
                addMessage(`Error: ${data.detail || 'Something went wrong.'}`, 'assistant');
            }

        } catch (err) {
            hideLoading();
            addMessage(`Connection Error: Ensure the server is running.`, 'assistant');
            console.error(err);
        }
    });
});
