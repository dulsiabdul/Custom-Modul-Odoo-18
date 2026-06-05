/** @odoo-module **/
// ✅ Import yang kompatibel Odoo 18
import { registry } from "@web/core/registry";
import { patch } from "@web/core/utils/patch";
import { Component, onMounted, onWillUnmount } from "@odoo/owl";

// ✅ Fungsi helper untuk RPC call (fallback jika import rpc gagal)
async function callRpc(endpoint, params) {
    const response = await fetch(endpoint, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
        },
        body: JSON.stringify({
            jsonrpc: '2.0',
            method: 'call',
            params: params,
            id: Math.floor(Math.random() * 1000000),
        }),
    });
    const result = await response.json();
    if (result.error) throw new Error(result.error.data.message);
    return result.result;
}

// ✅ Component yang aman untuk DOM manipulation
class WhatsAppChatWidget extends Component {
    setup() {
        onMounted(() => this.initChat());
        onWillUnmount(() => this.cleanup());
    }

    initChat() {
        const chatArea = document.querySelector('.o_whatsapp_messages_area');
        const inputArea = document.querySelector('.o_whatsapp_input_area');
        if (!chatArea || !inputArea) return;

        // Scroll to bottom
        setTimeout(() => {
            if (chatArea) chatArea.scrollTop = chatArea.scrollHeight;
        }, 300);

        const sendBtn = inputArea.querySelector('.o_whatsapp_send_btn');
        const textInput = inputArea.querySelector('#whatsapp_message_input');

        if (sendBtn && textInput) {
            // Simpan reference agar bisa di-cleanup
            this._handleSend = async () => {
                const text = textInput.value?.trim();
                if (!text) {
                    alert('Pesan tidak boleh kosong!');
                    return;
                }

                const urlParts = window.location.pathname.split('/').filter(Boolean);
                const convId = parseInt(urlParts[urlParts.length - 1]);
                if (isNaN(convId)) return;

                try {
                    await callRpc("/web/dataset/call_kw", {
                        model: "ivowaba.conversation",
                        method: "action_quick_send_text",
                        args: [[convId]],
                        kwargs: { text: text }
                    });
                    textInput.value = '';
                    // Update UI tanpa full reload jika memungkinkan
                    if (chatArea) chatArea.scrollTop = chatArea.scrollHeight;
                } catch (error) {
                    console.error('📤 Send failed:', error);
                    alert('Gagal mengirim: ' + (error.message || 'Cek log server'));
                }
            };

            sendBtn.addEventListener('click', this._handleSend);
            textInput.addEventListener('keydown', this._onKeydown);
        }
    }

    _onKeydown = (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            this._handleSend?.();
        }
    }

    cleanup() {
        // Bersihkan event listener jika perlu
        const inputArea = document.querySelector('.o_whatsapp_input_area');
        if (inputArea) {
            const sendBtn = inputArea.querySelector('.o_whatsapp_send_btn');
            const textInput = inputArea.querySelector('#whatsapp_message_input');
            if (sendBtn && this._handleSend) {
                sendBtn.removeEventListener('click', this._handleSend);
            }
            if (textInput) {
                textInput.removeEventListener('keydown', this._onKeydown);
            }
        }
    }
}

// ✅ Daftarkan ke registry - pilih yang sesuai use-case Anda
// Untuk view form, bisa pakai form_view_registry atau action_registry
registry.category("form_view_widgets").add("ivowaba_whatsapp_chat", WhatsAppChatWidget);