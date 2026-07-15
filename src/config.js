// Dekho Configuration Module
const origin = window.location.origin && window.location.origin !== 'null' ? window.location.origin : 'http://127.0.0.1:8000';
const isLocalDev = window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1' || !window.location.hostname;

export const CONFIG = {
    // API base URL for the Flask backend
    API_BASE: isLocalDev ? 'http://127.0.0.1:5000' : origin,
    // HLS stream base URL for MediaMTX HLS playback
    HLS_BASE: isLocalDev ? 'http://127.0.0.1:8888' : `${origin}/hls`
};
