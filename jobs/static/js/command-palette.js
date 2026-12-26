/** CommandPalette - AI-powered command interface for Job Tracker */
class CommandPalette {
    constructor() {
        this.elements = {};
        this.pendingAction = null;
        this.isOpen = false;
        
        this.bindEvents();
    }
    
    bindEvents() {
        document.addEventListener('DOMContentLoaded', () => {
            this.cacheElements();
            this.setupKeyboardShortcuts();
        });
    }
    
    cacheElements() {
        this.elements.palette = document.getElementById('command-palette');
        this.elements.input = document.getElementById('ai-input');
        this.elements.loading = document.getElementById('ai-loading');
        this.elements.confirmation = document.getElementById('ai-confirmation');
        this.elements.results = document.getElementById('ai-results');
        this.elements.error = document.getElementById('ai-error');
        this.elements.confirmText = document.getElementById('ai-confirm-text');
        this.elements.confirmYes = document.getElementById('ai-confirm-yes');
        this.elements.confirmNo = document.getElementById('ai-confirm-no');
        
        if (this.elements.input) {
            this.elements.input.addEventListener('keydown', (e) => {
                if (e.key === 'Enter') {
                    e.preventDefault();
                    this.submitInput();
                }
            });
        }
        
        if (this.elements.confirmYes) {
            this.elements.confirmYes.addEventListener('click', () => this.executeAction());
        }
        
        if (this.elements.confirmNo) {
            this.elements.confirmNo.addEventListener('click', () => this.closeConfirmation());
        }
    }
    
    setupKeyboardShortcuts() {
        document.addEventListener('keydown', (e) => {
            // Cmd/Ctrl+K to open
            if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
                e.preventDefault();
                this.open();
            }
            
            // Escape to close
            if (e.key === 'Escape' && this.isOpen) {
                this.close();
            }
        });
    }
    
    open() {
        if (this.elements.palette) {
            this.elements.palette.style.display = 'flex';
            this.isOpen = true;
            
            if (this.elements.input) {
                this.elements.input.focus();
            }
        }
    }
    
    close() {
        if (this.elements.palette) {
            this.elements.palette.style.display = 'none';
            this.isOpen = false;
            this.reset();
        }
    }
    
    reset() {
        if (this.elements.input) {
            this.elements.input.value = '';
        }
        
        this.hideAllSections();
        this.pendingAction = null;
    }
    
    hideAllSections() {
        if (this.elements.loading) this.elements.loading.style.display = 'none';
        if (this.elements.confirmation) this.elements.confirmation.style.display = 'none';
        if (this.elements.results) this.elements.results.style.display = 'none';
        if (this.elements.error) this.elements.error.style.display = 'none';
    }
    
    async submitInput() {
        const message = this.elements.input?.value?.trim();
        
        if (!message) return;
        
        this.hideAllSections();
        if (this.elements.loading) this.elements.loading.style.display = 'block';
        
        try {
            const response = await fetch('/api/ai/command/', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': this.getCSRFToken()
                },
                body: JSON.stringify({ message })
            });
            
            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }
            
            const result = await response.json();
            this.handleResult(result);
            
        } catch (error) {
            this.showError(`Failed to process command: ${error.message}`);
        }
    }
    
    handleResult(result) {
        this.hideAllSections();
        
        switch (result.status) {
            case 'ready':
                this.showConfirmation(result);
                break;
                
            case 'success':
                if (result.intent === 'query' || result.intent === 'list_jobs') {
                    this.showResults(result.results);
                } else {
                    this.showSuccess(result);
                }
                break;
                
            case 'low_confidence':
                this.showError(
                    `I'm not confident I understand (confidence: ${(result.confidence * 100).toFixed(0)}%). ` +
                    `Please rephrase or use a clearer command like "Applied to SRE at Google".`
                );
                break;
                
            case 'job_not_found':
                let msg = result.message || `Could not find a job matching '${result.target_company}'.`;
                if (result.suggestions && result.suggestions.length > 0) {
                    msg += '<br><br>Did you mean:<ul style="margin-top: 0.5rem; display: flex; flex-direction: column; gap: 0.25rem;">';
                    result.suggestions.forEach(s => {
                        msg += `<li>• ${s.company} - ${s.title}</li>`;
                    });
                    msg += '</ul>';
                }
                this.showError(msg);
                break;
                
            case 'unknown':
                this.showError(
                    result.message || 
                    "I couldn't understand what you want to do. Try commands like 'add job', 'update status', or 'show my applications'."
                );
                break;
                
            case 'error':
                this.showError(result.message || 'An error occurred while processing your command.');
                break;
                
            default:
                this.showError('Unexpected response from server.');
        }
    }
    
    showConfirmation(result) {
        this.pendingAction = result;
        
        let text = '';
        switch (result.intent) {
            case 'add_job':
                const jobData = result.data || {};
                text = `Add new job: <strong>${jobData.title || 'Unknown'}</strong> at <strong>${jobData.company || 'Unknown'}</strong>?`;
                if (jobData.status) {
                    text += `<br>Status: ${jobData.status}`;
                }
                break;
                
            case 'add_note':
                text = `Add note to <strong>${result.job_company} - ${result.job_title}</strong>:<br><em>${result.note_text || ''}</em>`;
                break;
                
            case 'update_job':
                text = `Update <strong>${result.job_company} - ${result.job_title}</strong>`;
                if (result.new_status) {
                    text += ` → status: <strong>${result.new_status}</strong>`;
                }
                if (result.note_text) {
                    text += `<br>Note: <em>${result.note_text}</em>`;
                }
                break;
                
            default:
                text = 'Execute this action?';
        }
        
        if (this.elements.confirmText) {
            this.elements.confirmText.innerHTML = text;
        }
        
        if (this.elements.confirmation) {
            this.elements.confirmation.style.display = 'block';
        }
    }
    
    closeConfirmation() {
        if (this.elements.confirmation) {
            this.elements.confirmation.style.display = 'none';
        }
        this.pendingAction = null;
    }
    
    async executeAction() {
        if (!this.pendingAction) return;
        
        this.hideAllSections();
        if (this.elements.loading) this.elements.loading.style.display = 'block';
        
        const payload = {
            intent: this.pendingAction.intent,
            data: this.pendingAction.data || {},
            job_id: this.pendingAction.job_id
        };
        
        // Add note_text to data for add_note and update_job intents
        if (this.pendingAction.note_text) {
            payload.data.note_text = this.pendingAction.note_text;
        }
        
        // Add new_status to data for update_job intent
        if (this.pendingAction.new_status) {
            payload.data.new_status = this.pendingAction.new_status;
        }
        
        try {
            const response = await fetch('/api/ai/execute/', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': this.getCSRFToken()
                },
                body: JSON.stringify(payload)
            });
            
            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }
            
            const result = await response.json();
            this.hideAllSections();
            
            if (result.status === 'success') {
                this.showSuccess(result);
                // Reset input on success
                if (this.elements.input) {
                    this.elements.input.value = '';
                }
            } else {
                this.showError(result.message || 'Failed to execute action');
            }
            
        } catch (error) {
            this.showError(`Failed to execute action: ${error.message}`);
        }
        
        this.pendingAction = null;
    }
    
    showResults(results) {
        if (!this.elements.results) return;
        
        let html = '';
        
        if (!results || results.length === 0) {
            html = '<p style="color: var(--muted);">No results found.</p>';
        } else {
            html = `<p style="color: var(--muted); margin-bottom: 0.75rem;">Found ${results.length} job(s):</p>`;
            html += '<div style="display: flex; flex-direction: column; gap: 0.5rem; max-height: 16rem; overflow-y: auto;">';
            
            results.forEach(job => {
                html += `
                    <div style="padding: 0.75rem; background: var(--bg); border: 1px solid var(--border); border-radius: 2px;">
                        <div style="display: flex; justify-content: space-between; align-items: flex-start;">
                            <div>
                                <div style="font-weight: 700; color: var(--fg);">${job.company}</div>
                                <div style="color: var(--fg);">${job.title}</div>
                            </div>
                            <span style="font-size: 10px; padding: 0.25rem 0.5rem; border-radius: 2px; background: var(--border); color: var(--fg);">${job.status}</span>
                        </div>
                        ${job.location ? `<div style="font-size: 10px; color: var(--muted); margin-top: 0.25rem;">${job.location}</div>` : ''}
                    </div>
                `;
            });
            
            html += '</div>';
        }
        
        this.elements.results.innerHTML = html;
        this.elements.results.style.display = 'block';
    }
    
    showSuccess(result) {
        let message = '';
        switch (result.action) {
            case 'add_job':
                message = `✓ Added job: <strong>${result.title}</strong> at <strong>${result.company}</strong>`;
                if (result.created === false) {
                    message += ' (updated existing)';
                }
                break;
            case 'add_note':
                message = `✓ Added note to <strong>${result.job_company} - ${result.job_title}</strong>`;
                break;
            case 'update_job':
                message = `✓ Updated <strong>${result.job_company} - ${result.job_title}</strong>`;
                if (result.new_status) {
                    message += ` → ${result.new_status}`;
                }
                break;
            default:
                message = '✓ Action completed successfully';
        }
        
        if (this.elements.results) {
            this.elements.results.innerHTML = `<div style="color: #4ade80;">${message}</div>`;
            this.elements.results.style.display = 'block';
        }
        
        // Auto-close after 2 seconds for simple success messages
        setTimeout(() => {
            this.close();
        }, 2000);
    }
    
    showError(message) {
        if (this.elements.error) {
            this.elements.error.innerHTML = `<span style="color: #f87171;">✗ ${message}</span>`;
            this.elements.error.style.display = 'block';
        }
    }
    
    getCSRFToken() {
        // Get CSRF token from cookie
        const name = 'csrftoken';
        let cookieValue = null;
        
        if (document.cookie && document.cookie !== '') {
            const cookies = document.cookie.split(';');
            for (let i = 0; i < cookies.length; i++) {
                const cookie = cookies[i].trim();
                if (cookie.substring(0, name.length + 1) === (name + '=')) {
                    cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                    break;
                }
            }
        }
        
        // Fallback: get from meta tag if available
        if (!cookieValue) {
            const meta = document.querySelector('meta[name="csrf-token"]');
            if (meta) {
                cookieValue = meta.getAttribute('content');
            }
        }
        
        return cookieValue;
    }
}

// Auto-initialize on DOMContentLoaded
document.addEventListener('DOMContentLoaded', () => {
    window.commandPalette = new CommandPalette();
});
