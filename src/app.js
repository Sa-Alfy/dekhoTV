import { AppState } from './state.js';
import { M3UParser } from './parser.js';
import { UIManager } from './ui.js';
import { StreamPlayer } from './player.js';

document.addEventListener('DOMContentLoaded', () => {

    UIManager.init(
        async (fileContent) => {
            AppState.update({ isLoading: true });
            const channels = await M3UParser.parseAsync(fileContent);
            AppState.update({
                channels,
                currentChannelIndex: null,
                activeStreamIndex: 0,
                isLoading: false
            });
        },
        (index) => {
            const state = AppState.getState();
            const channel = state.channels[index];
            if (channel) {
                const recent = [channel.url, ...state.recentlyWatched.filter(u => u !== channel.url)].slice(0, 20);
                localStorage.setItem('dekho_recent', JSON.stringify(recent));
                AppState.update({
                    currentChannelIndex: index,
                    activeStreamIndex: 0,
                    isLoading: true,
                    recentlyWatched: recent
                });
            } else {
                AppState.update({ currentChannelIndex: index, activeStreamIndex: 0, isLoading: true });
            }
        }
    );

    StreamPlayer.init((channel, currentStreamIndex) => {
        const streams = channel.streams?.length ? channel.streams : [channel.url];
        if (currentStreamIndex + 1 < streams.length) {
            AppState.update({ activeStreamIndex: currentStreamIndex + 1, isLoading: true });
        } else {
            const updatedChannels = [...AppState.getState().channels];
            updatedChannels[AppState.getState().currentChannelIndex].status = 'completely-dead';
            AppState.update({ channels: updatedChannels, isLoading: false });
        }
    });

    AppState.subscribe((state) => {
        UIManager.renderAll(state);
        if (state.currentChannelIndex !== null) StreamPlayer.loadChannel(state);
    });

    // Restore last URL or use default
    const saved = localStorage.getItem('dekho_last_url');
    if (saved) document.getElementById('m3u-url-input').value = saved;
    document.getElementById('load-url-btn').click();
});
