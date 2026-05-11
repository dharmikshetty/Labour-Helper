document.addEventListener('DOMContentLoaded', () => {
    const chatForm = document.getElementById('chatForm');
    const textInput = document.getElementById('textInput');
    const micBtn = document.getElementById('micBtn');
    const messageList = document.getElementById('messageList');
    const uploadStatus = document.getElementById('uploadStatus');
    const chatWindow = document.getElementById('chatWindow');
    const audioPlayer = document.getElementById('audioPlayer');
    const audioStatus = document.getElementById('audioStatus');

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

    const clearAudioStatus = () => {
        audioStatus.textContent = '';
    };

    const handleAudioResponse = async (data) => {
        if (!data.audio_url) {
            audioPlayer.hidden = true;
            audioStatus.textContent = data.audio_status || 'Voice response unavailable.';
            return;
        }

        audioPlayer.hidden = false;
        audioPlayer.src = `${data.audio_url}?t=${new Date().getTime()}`;
        audioStatus.textContent = 'Voice response ready.';

        try {
            await audioPlayer.play();
        } catch (error) {
            audioStatus.textContent = 'Voice response ready. Press play to listen.';
            console.error('Error playing audio:', error);
        }
    };

    // MediaRecorder setup
    let mediaRecorder;
    let audioChunks = [];
    let isRecording = false;

    const getPreferredMimeType = () => {
        const candidates = [
            'audio/webm;codecs=opus',
            'audio/webm',
            'audio/mp4',
            'audio/ogg;codecs=opus'
        ];

        for (const mimeType of candidates) {
            if (window.MediaRecorder && MediaRecorder.isTypeSupported(mimeType)) {
                return mimeType;
            }
        }

        return '';
    };

    const extensionForMimeType = (mimeType) => {
        if (mimeType.startsWith('audio/webm')) return 'webm';
        if (mimeType.startsWith('audio/mp4')) return 'm4a';
        if (mimeType.startsWith('audio/ogg')) return 'ogg';
        return 'webm';
    };

    micBtn.addEventListener('click', async () => {
        if (!isRecording) {
            try {
                const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
                const mimeType = getPreferredMimeType();
                mediaRecorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
                
                mediaRecorder.ondataavailable = event => {
                    if (event.data.size > 0) audioChunks.push(event.data);
                };
                
                mediaRecorder.onstop = async () => {
                    const recordedMimeType = mediaRecorder.mimeType || mimeType || 'audio/webm';
                    const audioBlob = new Blob(audioChunks, { type: recordedMimeType });
                    const audioExtension = extensionForMimeType(recordedMimeType);
                    audioChunks = [];
                    
                    showLoading();
                    clearAudioStatus();
                    const formData = new FormData();
                    formData.append('audio', audioBlob, `recording.${audioExtension}`);
                    
                    try {
                        const response = await fetch('/chat', { method: 'POST', body: formData });
                        const data = await response.json();
                        
                        if (response.ok) {
                            hideLoading();
                            addMessage(data.input_prompt || `[Sent Voice Message]`, 'user');
                            addMessage(data.text_response, 'assistant');
                            handleAudioResponse(data);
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
        clearAudioStatus();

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
                await handleAudioResponse(data);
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
