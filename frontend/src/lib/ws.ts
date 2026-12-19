/** WebSocket client for real-time traffic data. */

const WS_URL = process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000/ws/traffic";

type MessageHandler = (data: unknown) => void;

class TrafficWebSocket {
  private ws: WebSocket | null = null;
  private handlers: Set<MessageHandler> = new Set();
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private shouldReconnect = false;

  connect(): void {
    if (
      this.ws &&
      (this.ws.readyState === WebSocket.OPEN ||
        this.ws.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }

    this.shouldReconnect = true;
    const ws = new WebSocket(WS_URL);
    this.ws = ws;

    ws.onopen = () => {
      if (!this.shouldReconnect || this.ws !== ws) {
        ws.close();
        return;
      }
      console.log("[WS] Connected to traffic feed");
      if (this.reconnectTimer) {
        clearTimeout(this.reconnectTimer);
        this.reconnectTimer = null;
      }
    };

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        this.handlers.forEach((handler) => handler(data));
      } catch {
        // Ignore non-JSON messages (e.g., ack)
      }
    };

    ws.onclose = () => {
      if (this.ws === ws) {
        this.ws = null;
      }
      console.log("[WS] Disconnected");
      if (this.shouldReconnect) {
        this.reconnectTimer = setTimeout(() => this.connect(), 2000);
      }
    };

    ws.onerror = (err) => {
      if (this.shouldReconnect) {
        console.error("[WS] Error:", err);
      }
    };
  }

  disconnect(): void {
    this.shouldReconnect = false;
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.ws) {
      // Avoid closing while CONNECTING (e.g. React StrictMode double-mount);
      // onopen will close it cleanly once established.
      if (this.ws.readyState === WebSocket.OPEN) {
        this.ws.close();
      }
      this.ws = null;
    }
  }

  subscribe(handler: MessageHandler): () => void {
    this.handlers.add(handler);
    return () => this.handlers.delete(handler);
  }

  get isConnected(): boolean {
    return this.ws?.readyState === WebSocket.OPEN;
  }
}

export const trafficWS = new TrafficWebSocket();
