import { CONFIG } from './config.js';


// UI helpers
const setLoading = (on) => document.getElementById('player-container').classList.toggle('is-loading', on);
const setError   = (on, msg = 'Stream unavailable') => {
    const el = document.getElementById('error-state');
    document.querySelector('.error-msg').textContent = msg;
    el.classList.toggle('visible', on);
};
const setEmpty   = (on) => document.getElementById('empty-state').classList.toggle('visible', on);

export const StreamPlayer = {
    hls: null,
    video: null,
    _url: null,
    _stallTimer: null,
    _retryCount: 0,
    MAX_RETRIES: 3,
    onFailover: null,

    // ── init ─────────────────────────────────────────────────────────────────
    init(onFailover) {
        this.video    = document.getElementById('video-player');
        this.onFailover = onFailover;

        // Error / retry UI buttons
        document.getElementById('error-retry-btn').addEventListener('click', () => {
            setError(false);
            this._retryCount = 0;
            this._url = null;
            this._load(this._channel, this._streamUrl);
        });
        document.getElementById('error-next-btn').addEventListener('click', () => {
            setError(false);
            if (this.onFailover) this.onFailover(this._channel, this._streamIndex);
        });
        document.getElementById('retry-btn').addEventListener('click', () => this.retry());

        // Keyboard shortcuts
        document.addEventListener('keydown', (e) => {
            if (['INPUT', 'TEXTAREA'].includes(document.activeElement?.tagName)) return;
            switch (e.key) {
                case ' ':      e.preventDefault(); this.video.paused ? this.video.play() : this.video.pause(); break;
                case 'f': case 'F': this._toggleFullscreen(); break;
                case 'm': case 'M': this.video.muted = !this.video.muted; break;
                case 'ArrowUp':   e.preventDefault(); this.video.volume = Math.min(1, this.video.volume + 0.1); break;
                case 'ArrowDown': e.preventDefault(); this.video.volume = Math.max(0, this.video.volume - 0.1); break;
            }
        });

        // Restore volume
        const saved = parseFloat(localStorage.getItem('dekho_vol'));
        if (!isNaN(saved)) this.video.volume = saved;
        this.video.addEventListener('volumechange', () => {
            localStorage.setItem('dekho_vol', this.video.volume);
        });

        // Stall watchdog
        this.video.addEventListener('waiting', () => this._onStall());
        this.video.addEventListener('playing',  () => this._clearStall());
        this.video.addEventListener('playing',  () => { setLoading(false); setError(false); });
    },

    // ── public API ───────────────────────────────────────────────────────────
    async loadChannel(state) {
        if (!state.channels?.length || state.currentChannelIndex === null) return;

        const channel  = state.channels[state.currentChannelIndex];
        const streams  = channel.streams?.length ? channel.streams : [channel.url];
        const url      = streams[state.activeStreamIndex] || streams[0];
        if (!url) return;

        if (url === this._streamUrl && this._url) return;

        this._channel     = channel;
        this._streamUrl   = url;
        this._streamIndex = state.activeStreamIndex;
        this._retryCount  = 0;
        this._pendingSelectUrl = url;

        setLoading(true);
        setError(false);
        setEmpty(false);

        try {
            const hlsUrl = await this._selectChannelApi(url);
            if (this._pendingSelectUrl !== url) return;
            this._load(channel, hlsUrl);
        } catch (err) {
            if (this._pendingSelectUrl !== url) return;
            console.error('[Player] Failed to select channel:', err);
            setLoading(false);
            setError(true, err.message || 'Failed to initialize stream');
        }
    },

    async retry() {
        this._retryCount = 0;
        setError(false);
        if (this._channel && this._streamUrl) {
            setLoading(true);
            try {
                const hlsUrl = await this._selectChannelApi(this._streamUrl);
                this._load(this._channel, hlsUrl);
            } catch (err) {
                setLoading(false);
                setError(true, err.message || 'Failed to initialize stream');
            }
        }
    },

    async _selectChannelApi(url) {
        const response = await fetch(`${CONFIG.API_BASE}/api/channel/select`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ url })
        });
        if (!response.ok) {
            const data = await response.json().catch(() => ({}));
            throw new Error(data.error || `Server error: ${response.status}`);
        }
        const data = await response.json();
        if (!data.hls_url) {
            throw new Error('No playback URL returned by server');
        }
        return data.hls_url;
    },

    // ── internals ────────────────────────────────────────────────────────────
    _load(channel, url) {
        this._url = url;
        this._teardown();
        setLoading(true);
        setError(false);
        setEmpty(false);

        if (window.Hls?.isSupported()) {
            this.hls = new Hls({
                enableWorker: true,
                maxBufferLength: 60,
                maxMaxBufferLength: 120,
                maxBufferSize: 60 * 1000 * 1000,
                maxBufferHole: 0.5,
                startFragPrefetch: true,
                abrEwmaDefaultEstimate: 1_000_000,
                highBufferWatchdogPeriod: 3,
                nudgeMaxRetry: 5,
                nudgeOffset: 0.2,
                fragLoadingMaxRetry: 4,
                fragLoadingRetryDelay: 1000,
                manifestLoadingMaxRetry: 3,
                levelLoadingMaxRetry: 3,
            });

            this.hls.loadSource(url);
            this.hls.attachMedia(this.video);

            this.hls.on(Hls.Events.MANIFEST_PARSED, () => {
                this.video.play().catch(() => {});
            });

            this.hls.on(Hls.Events.ERROR, (_, data) => {
                if (!data.fatal) return;
                console.warn('[HLS] fatal', data.type, data.details);
                this._teardown();
                this._handleFail(channel);
            });

        } else if (this.video.canPlayType('application/vnd.apple.mpegurl')) {
            // Safari native HLS
            this.video.src = url;
            this.video.addEventListener('error', () => this._handleFail(channel), { once: true });
            this.video.load();
            this.video.play().catch(() => {});
        } else {
            // Fallback: direct src (MP4 / non-HLS)
            this.video.src = url;
            this.video.addEventListener('error', () => this._handleFail(channel), { once: true });
            this.video.load();
            this.video.play().catch(() => {});
        }
    },

    _handleFail(channel) {
        setLoading(false);
        if (this._retryCount < this.MAX_RETRIES) {
            this._retryCount++;
            console.log(`[Player] retry ${this._retryCount}/${this.MAX_RETRIES}`);
            setTimeout(() => this._load(channel, this._url), 1500 * this._retryCount);
        } else {
            // All retries exhausted — show error UI, don't auto-failover
            setError(true, 'Stream failed after retries');
        }
    },

    _onStall() {
        clearTimeout(this._stallTimer);
        this._stallTimer = setTimeout(() => {
            if (this.video.paused) return;
            console.warn('[Player] stall detected, nudging');
            if (this.hls) {
                this.hls.startLoad();
            } else {
                const t = this.video.currentTime;
                this.video.currentTime = t + 0.1;
            }
        }, 8000); // 8s stall before nudge
    },

    _clearStall() {
        clearTimeout(this._stallTimer);
    },

    _teardown() {
        this._clearStall();
        if (this.hls) { this.hls.destroy(); this.hls = null; }
        this.video.removeAttribute('src');
        this.video.load();
    },

    _toggleFullscreen() {
        if (!document.fullscreenElement) {
            document.getElementById('player-container').requestFullscreen?.();
        } else {
            document.exitFullscreen?.();
        }
    }
};
