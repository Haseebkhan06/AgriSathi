document.addEventListener('DOMContentLoaded', () => {
  const messagesEl = document.getElementById('chat-messages');
  const inputEl = document.getElementById('chat-input');
  const sendBtn = document.getElementById('send-btn');

  function appendMessage(text, who) {
    const div = document.createElement('div');
    div.className = 'message ' + who;
    const bubble = document.createElement('div');
    bubble.className = 'bubble';
    bubble.innerText = text;
    div.appendChild(bubble);
    messagesEl.appendChild(div);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  // Keep conversation history for multi-turn chat. Persist in localStorage.
  const STORAGE_KEY = 'agri_chat_history_v1';
  let conversation = [];
  try {
    const raw = localStorage.getItem(STORAGE_KEY) || '[]';
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) conversation = parsed;
  } catch (e) { conversation = []; }

  // Render any stored messages on load
  if (conversation.length && messagesEl) {
    conversation.forEach((m) => appendMessage(m.content, m.role === 'user' ? 'user' : 'bot'));
  }

  async function sendMessage() {
    const text = inputEl.value.trim();
    if (!text) return;

    appendMessage(text, 'user');
    conversation.push({ role: 'user', content: text });
    localStorage.setItem(STORAGE_KEY, JSON.stringify(conversation.slice(-50)));

    inputEl.value = '';

    // show typing indicator while awaiting
    const typingEl = document.createElement('div');
    typingEl.className = 'message bot typing';
    typingEl.innerHTML = `<div class="bubble"> <span class="typing-dots"><span></span><span></span><span></span></span></div>`;
    messagesEl.appendChild(typingEl);
    messagesEl.scrollTop = messagesEl.scrollHeight;

    try {
      // Send current history along with new message to support multi-turn
      const payload = { message: text, history: conversation.slice(-10) };

      const res = await fetch('/chatbot/api/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });

      const data = await res.json();

      if (data && data.reply) {
        typingEl.querySelector('.bubble').innerText = data.reply;
        // add assistant reply to conversation history (avoid duplication)
        const last = conversation[conversation.length - 1];
        if (!last || last.content !== data.reply) {
          conversation.push({ role: 'assistant', content: data.reply });
          localStorage.setItem(STORAGE_KEY, JSON.stringify(conversation.slice(-50)));
        }
        // if widget closed, increment unread badge
        if (widget && (widget.style.display === 'none' || widget.getAttribute('aria-hidden') === 'true')) {
          const b = getLauncherBadge();
          b.innerText = String(Number(b.innerText || '0') + 1);
          b.style.display = 'inline-block';
        }
      } else {
        typingEl.querySelector('.bubble').innerText = 'Sorry, no reply from server.';
      }
    } catch (err) {
      typingEl.querySelector('.bubble').innerText = 'Error: ' + (err.message || 'Request failed');
    }
  }

  // Attach handlers
  sendBtn.addEventListener('click', sendMessage);
  inputEl.addEventListener('keydown', (e) => { if (e.key === 'Enter') sendMessage(); });

  // Optional: wire a floating launcher & close button if present on the page
  const launcher = document.getElementById('agri-chat-launcher');
  const widget = document.getElementById('agri-chat-widget');
  const closeBtn = document.getElementById('agri-chat-close');
  const minimizeBtnId = 'agri-chat-minimize';

  if (launcher && widget) {
    function openWidget() {
      widget.style.display = 'flex';
      widget.classList.remove('agri-minimized');
      widget.setAttribute('aria-hidden','false');
      // clear unread badge when opening
      const badge = getLauncherBadge(); if (badge) { badge.innerText = '0'; badge.style.display = 'none'; }
      setTimeout(()=>{ const ip = document.getElementById('chat-input'); if(ip) ip.focus(); }, 50);
    }
    function closeWidget() {
      widget.style.display = 'none';
      widget.setAttribute('aria-hidden','true');
    }
    launcher.addEventListener('click', () => {
      const shown = widget.style.display !== 'none' && widget.style.display !== '';
      if (shown) closeWidget(); else openWidget();
    });
    launcher.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); launcher.click(); } });

    // add minimize button into header
    if (closeBtn) {
      closeBtn.addEventListener('click', closeWidget);
      const min = document.createElement('button');
      min.id = minimizeBtnId; min.className = 'agri-chat-minimize'; min.title = 'Minimize'; min.innerHTML = '_';
      min.style.marginLeft = '8px'; min.style.opacity = '0.9';
      closeBtn.parentElement.appendChild(min);
      min.addEventListener('click', ()=>{
        widget.classList.toggle('agri-minimized');
        // when minimized, keep visible but smaller
        if (widget.classList.contains('agri-minimized')) {
          // focus launcher when minimized
          launcher.focus();
        } else {
          const ip = document.getElementById('chat-input'); if(ip) ip.focus();
        }
      });
    }

  }

  // helper: get or create unread badge on launcher
  function getLauncherBadge(){
    if(!launcher) return { innerText: '0', style: { display: 'none' } };
    let b = launcher.querySelector('.agri-unread-badge');
    if(!b){
      b = document.createElement('span');
      b.className = 'agri-unread-badge';
      b.style.cssText = 'position:absolute;right:6px;top:6px;background:#ff4d4f;color:white;border-radius:10px;padding:2px 6px;font-size:12px;display:none';
      launcher.style.position='fixed';
      launcher.appendChild(b);
    }
    return b;
  }

});
