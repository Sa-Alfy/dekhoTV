let state = {
    channels: [],
    currentChannelIndex: null,
    activeStreamIndex: 0,
    favorites: JSON.parse(localStorage.getItem('dekho_favorites') || '[]'),
    recentlyWatched: JSON.parse(localStorage.getItem('dekho_recent') || '[]')
};
const listeners = [];

export const AppState = {
    getState() {
        return state;
    },
    update(newState) {
        state = { ...state, ...newState };
        listeners.forEach(listener => listener(state));
    },
    subscribe(listener) {
        listeners.push(listener);
        listener(state);
        return () => {
            const idx = listeners.indexOf(listener);
            if (idx > -1) listeners.splice(idx, 1);
        };
    }
};
