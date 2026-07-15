import { AppState } from './state.js';
import { StreamPlayer } from './player.js';
import { CONFIG } from './config.js';

// ─── Virtual Scroller ────────────────────────────────────────────────────────
// Renders only the visible slice of the channel list.
// O(visible rows) DOM nodes, not O(total channels).
// Helper to safely highlight matched search terms
function highlightText(text, query) {
    if (!query) {
        const el = document.createElement('span');
        el.textContent = text;
        return el;
    }
    const terms = query.split(/\s+/).filter(Boolean);
    if (!terms.length) {
        const el = document.createElement('span');
        el.textContent = text;
        return el;
    }
    let escaped = text
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');

    const sortedTerms = [...terms].sort((a, b) => b.length - a.length);
    const escapedTerms = sortedTerms.map(term => term.replace(/[-\/\\^$*+?.()|[\]{}]/g, '\\$&'));
    const regex = new RegExp(`(${escapedTerms.join('|')})`, 'gi');
    escaped = escaped.replace(regex, '<mark class="search-highlight">$1</mark>');

    const el = document.createElement('span');
    el.innerHTML = escaped;
    return el;
}

const VirtualList = {
    ROW_H: 56,          // px — must match CSS .channel-item height
    OVERSCAN: 5,        // extra rows above/below viewport

    container: null,    // the <ul>
    spacerTop: null,    // empty div that pushes rendered rows down
    spacerBot: null,    // empty div that keeps scrollbar correct
    items: [],          // current filtered channel array
    activeOriginalIndex: null,
    searchQuery: '',
    onSelect: null,

    mount(container) {
        this.container = container;
        this.container.style.position = 'relative';
        this.container.style.overflow = 'hidden auto';

        this.spacerTop = document.createElement('div');
        this.spacerTop.style.flexShrink = '0';
        this.container.appendChild(this.spacerTop);

        this.rowsHost = document.createElement('ul');
        this.rowsHost.style.listStyle = 'none';
        this.container.appendChild(this.rowsHost);

        this.spacerBot = document.createElement('div');
        this.spacerBot.style.flexShrink = '0';
        this.container.appendChild(this.spacerBot);

        this.container.addEventListener('scroll', () => this._paint(), { passive: true });
    },

    setItems(items, activeOriginalIndex, searchQuery = '') {
        this.items = items;
        this.activeOriginalIndex = activeOriginalIndex;
        this.searchQuery = searchQuery;
        this._paint();
    },

    scrollToActive() {
        const idx = this.items.findIndex(ch => ch._originalIndex === this.activeOriginalIndex);
        if (idx === -1) return;
        const top = idx * this.ROW_H;
        const viewH = this.container.clientHeight;
        const curScroll = this.container.scrollTop;
        // Only scroll if not already visible
        if (top < curScroll || top + this.ROW_H > curScroll + viewH) {
            this.container.scrollTop = Math.max(0, top - viewH / 2 + this.ROW_H / 2);
        }
    },

    _paint() {
        if (!this.items.length) {
            this.spacerTop.style.height = '0px';
            this.spacerBot.style.height = '0px';
            this.rowsHost.innerHTML = '';
            return;
        }

        const totalH = this.items.length * this.ROW_H;
        const scrollTop = this.container.scrollTop;
        const viewH = this.container.clientHeight || 500;

        const firstVisible = Math.floor(scrollTop / this.ROW_H);
        const start = Math.max(0, firstVisible - this.OVERSCAN);
        const end = Math.min(this.items.length, firstVisible + Math.ceil(viewH / this.ROW_H) + this.OVERSCAN);

        this.spacerTop.style.height = `${start * this.ROW_H}px`;
        this.spacerBot.style.height = `${(this.items.length - end) * this.ROW_H}px`;

        // Diff: only re-render if window changed
        const curStart = parseInt(this.rowsHost.dataset.start ?? '-1');
        const curEnd   = parseInt(this.rowsHost.dataset.end   ?? '-1');
        if (curStart === start && curEnd === end) return;

        this.rowsHost.dataset.start = start;
        this.rowsHost.dataset.end   = end;
        this.rowsHost.innerHTML = '';

        const frag = document.createDocumentFragment();
        for (let i = start; i < end; i++) {
            frag.appendChild(this._buildRow(this.items[i], this.searchQuery));
        }
        this.rowsHost.appendChild(frag);
    },

    _buildRow(channel, searchQuery) {
        const isActive = channel._originalIndex === this.activeOriginalIndex;
        const li = document.createElement('li');
        li.className = 'channel-item' +
            (isActive ? ' active' : '') +
            (channel.status === 'completely-dead' ? ' dead' : '');
        li.style.height = this.ROW_H + 'px';

        // Logo
        const logo = document.createElement('div');
        logo.className = 'ch-logo';
        if (channel.logo) {
            const img = document.createElement('img');
            img.src = channel.logo;
            img.alt = '';
            img.loading = 'lazy';
            img.onerror = () => { logo.textContent = (channel.name[0] || '?').toUpperCase(); };
            logo.appendChild(img);
        } else {
            logo.textContent = (channel.name[0] || '?').toUpperCase();
        }
        li.appendChild(logo);

        // Info
        const info = document.createElement('div');
        info.className = 'ch-info';
        const nm = document.createElement('div');
        nm.className = 'ch-name';
        nm.appendChild(highlightText(channel.name, searchQuery));
        info.appendChild(nm);
        if (channel.group) {
            const grp = document.createElement('div');
            grp.className = 'ch-group';
            grp.textContent = channel.group;
            info.appendChild(grp);
        }
        li.appendChild(info);

        // Playing dot
        if (isActive) {
            const dot = document.createElement('div');
            dot.className = 'playing-dot';
            li.appendChild(dot);
        }

        // Actions wrapper (Favorites + Retry)
        const actions = document.createElement('div');
        actions.className = 'ch-actions';

        const isFav = AppState.getState().favorites.includes(channel.url);
        const favBtn = document.createElement('button');
        favBtn.className = 'ch-fav' + (isFav ? ' active' : '');
        favBtn.textContent = '★';
        favBtn.title = isFav ? 'Remove from Favorites' : 'Add to Favorites';
        favBtn.addEventListener('click', e => {
            e.stopPropagation();
            const state = AppState.getState();
            let favs = [...state.favorites];
            if (favs.includes(channel.url)) {
                favs = favs.filter(u => u !== channel.url);
            } else {
                favs.push(channel.url);
            }
            localStorage.setItem('dekho_favorites', JSON.stringify(favs));
            AppState.update({ favorites: favs });
        });
        actions.appendChild(favBtn);

        const retryBtn = document.createElement('button');
        retryBtn.className = 'ch-refresh';
        retryBtn.textContent = '↺';
        retryBtn.title = 'Retry stream';
        retryBtn.addEventListener('click', e => {
            e.stopPropagation();
            StreamPlayer.retry();
        });
        actions.appendChild(retryBtn);

        li.appendChild(actions);

        li.addEventListener('click', () => {
            if (this.onSelect) this.onSelect(channel._originalIndex);
        });

        return li;
    }
};;

// ─── UIManager ───────────────────────────────────────────────────────────────
export const UIManager = {
    onChannelSelect: null,
    _activeFilter: 'all',
    _activeGroup: 'All',
    _activeCountry: 'All',
    _searchQuery: '',
    _lastChannelLen: -1,
    _lastActiveIndex: null,

    init(onUpload, onChannelSelect) {
        this.onChannelSelect = onChannelSelect;

        // Mount virtual list
        const listEl = document.getElementById('channel-list');
        VirtualList.mount(listEl);
        VirtualList.onSelect = (idx) => { if (this.onChannelSelect) this.onChannelSelect(idx); };

        // File upload
        document.getElementById('m3u-upload').addEventListener('change', e => {
            const file = e.target.files[0];
            if (!file) return;
            const reader = new FileReader();
            reader.onload = ev => onUpload(ev.target.result);
            reader.readAsText(file);
        });

        // URL load
        document.getElementById('load-url-btn').addEventListener('click', async () => {
            const url = document.getElementById('m3u-url-input').value.trim();
            if (!url) return;
            const btn = document.getElementById('load-url-btn');
            btn.textContent = 'Loading…';
            btn.disabled = true;
            try {
                const resp = await fetch(`${CONFIG.API_BASE}/api/playlist?url=${encodeURIComponent(url)}`);
                const text = await resp.text();
                localStorage.setItem('dekho_last_url', url);
                onUpload(text);
            } catch {
                alert('Failed to load playlist. Is the Python proxy running on port 5000?');
            } finally {
                btn.textContent = 'Load';
                btn.disabled = false;
            }
        });

        // Theater mode
        document.getElementById('toggle-sidebar').addEventListener('click', () => {
            document.getElementById('main-layout').classList.toggle('theater-mode');
        });

        // Search inputs & Hotkeys
        const searchInput = document.getElementById('channel-search');
        const clearBtn = document.getElementById('clear-search-btn');

        // Focus search on "/" key
        document.addEventListener('keydown', (e) => {
            if (['INPUT', 'TEXTAREA'].includes(document.activeElement?.tagName)) {
                if (e.key === 'Escape' && document.activeElement === searchInput) {
                    searchInput.blur();
                }
                return;
            }
            if (e.key === '/') {
                e.preventDefault();
                searchInput.focus();
                searchInput.select();
            }
        });

        searchInput.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') {
                searchInput.value = '';
                this._searchQuery = '';
                clearBtn.style.display = 'none';
                searchInput.blur();
                this._applyFilter(AppState.getState());
            }
        });

        // Search input logic with debounce
        let searchTimer;
        searchInput.addEventListener('input', e => {
            const val = e.target.value;
            clearBtn.style.display = val ? 'flex' : 'none';
            clearTimeout(searchTimer);
            searchTimer = setTimeout(() => {
                this._searchQuery = val.toLowerCase().trim();
                this._applyFilter(AppState.getState());
            }, 120);
        });

        clearBtn.addEventListener('click', () => {
            searchInput.value = '';
            this._searchQuery = '';
            clearBtn.style.display = 'none';
            this._applyFilter(AppState.getState());
            searchInput.focus();
        });

        // Quick Filters click handlers
        const badges = document.querySelectorAll('.filter-badge');
        badges.forEach(badge => {
            badge.addEventListener('click', () => {
                badges.forEach(b => b.classList.remove('active'));
                badge.classList.add('active');
                this._activeFilter = badge.dataset.filter;
                this._applyFilter(AppState.getState());
            });
        });

        // Group & Country selects
        document.getElementById('group-select').addEventListener('change', e => {
            this._activeGroup = e.target.value;
            this._applyFilter(AppState.getState());
        });
        document.getElementById('country-select').addEventListener('change', e => {
            this._activeCountry = e.target.value;
            this._applyFilter(AppState.getState());
        });

        // Retry button
        document.getElementById('retry-btn').addEventListener('click', () => {
            StreamPlayer.retry();
        });
    },

    // Full render triggered by state subscription
    renderAll(state) {
        this._renderLoading(state);
        this._renderNowPlaying(state);

        // Only rebuild filter dropdowns when channels array changes
        if (state.channels?.length !== this._lastChannelLen) {
            this._lastChannelLen = state.channels?.length ?? 0;
            this._renderFilters(state);
        }

        this._applyFilter(state);
        this._renderEmptyState(state);
    },

    _renderLoading(state) {
        document.getElementById('player-container').classList.toggle('is-loading', !!state.isLoading);
    },

    _renderNowPlaying(state) {
        const bar  = document.getElementById('now-playing-bar');
        const name = document.getElementById('now-playing-name');
        if (state.channels?.length && state.currentChannelIndex !== null) {
            name.textContent = state.channels[state.currentChannelIndex]?.name ?? '';
            bar.classList.remove('hidden');
        } else {
            bar.classList.add('hidden');
        }
    },

    _renderEmptyState(state) {
        const hasChannel = state.channels?.length > 0 && state.currentChannelIndex !== null;
        document.getElementById('empty-state').classList.toggle('visible', !hasChannel);
    },

    _renderFilters(state) {
        if (!state.channels?.length) return;

        // Group Dropdown Options
        const groupSelect = document.getElementById('group-select');
        const groups = {};
        state.channels.forEach(ch => {
            const g = ch.group || 'Uncategorized';
            groups[g] = (groups[g] || 0) + 1;
        });

        const sortedGroups = Object.keys(groups).sort((a, b) => a.localeCompare(b));
        groupSelect.innerHTML = '<option value="All">All Groups</option>';
        sortedGroups.forEach(g => {
            const opt = document.createElement('option');
            opt.value = g;
            opt.textContent = `${g} (${groups[g]})`;
            groupSelect.appendChild(opt);
        });

        // Country Dropdown Options
        const countrySelect = document.getElementById('country-select');
        const countries = {};
        const regionNames = new Intl.DisplayNames(['en'], { type: 'region' });

        state.channels.forEach(ch => {
            const c = ch.country || 'Unknown';
            countries[c] = (countries[c] || 0) + 1;
        });

        const sortedCountries = Object.keys(countries).sort((a, b) => {
            if (a === 'Unknown') return 1;
            if (b === 'Unknown') return -1;
            return a.localeCompare(b);
        });

        countrySelect.innerHTML = '<option value="All">All Countries</option>';
        sortedCountries.forEach(c => {
            const opt = document.createElement('option');
            opt.value = c;
            let label = c;
            if (c !== 'Unknown') {
                try {
                    label = regionNames.of(c) || c;
                } catch {
                    label = c;
                }
            }
            opt.textContent = `${label} (${countries[c]})`;
            countrySelect.appendChild(opt);
        });

        // Restore active values if they still exist
        groupSelect.value = this._activeGroup || 'All';
        countrySelect.value = this._activeCountry || 'All';
    },

    // Build the filtered array and hand it to VirtualList — no DOM thrash
    _applyFilter(state) {
        if (!state.channels?.length) {
            document.getElementById('channel-count').textContent = '0 channels';
            VirtualList.setItems([], null);
            return;
        }

        let filtered = state.channels;

        // Quick badges filters
        if (this._activeFilter === 'favorites') {
            filtered = filtered.filter(ch => state.favorites.includes(ch.url));
        } else if (this._activeFilter === 'recents') {
            const urlMap = new Map(state.channels.map(ch => [ch.url, ch]));
            filtered = state.recentlyWatched
                .map(url => urlMap.get(url))
                .filter(Boolean);
        } else if (this._activeFilter === 'online') {
            filtered = filtered.filter(ch => ch.status !== 'completely-dead');
        }

        // Group select filter
        if (this._activeGroup && this._activeGroup !== 'All') {
            filtered = filtered.filter(ch => (ch.group || 'Uncategorized') === this._activeGroup);
        }

        // Country select filter
        if (this._activeCountry && this._activeCountry !== 'All') {
            filtered = filtered.filter(ch => (ch.country || 'Unknown') === this._activeCountry);
        }

        // Search multi-term filter
        if (this._searchQuery) {
            const terms = this._searchQuery.split(/\s+/).filter(Boolean);
            filtered = filtered.filter(ch => {
                const nameLower = ch.name.toLowerCase();
                const groupLower = (ch.group || '').toLowerCase();
                return terms.every(term => nameLower.includes(term) || groupLower.includes(term));
            });
        }

        document.getElementById('channel-count').textContent = `${filtered.length.toLocaleString()} channels`;

        VirtualList.activeOriginalIndex = state.currentChannelIndex;
        VirtualList.setItems(filtered, state.currentChannelIndex, this._searchQuery);

        // Scroll active channel into view only if selection actually changed
        if (state.currentChannelIndex !== null && state.currentChannelIndex !== this._lastActiveIndex) {
            this._lastActiveIndex = state.currentChannelIndex;
            VirtualList.scrollToActive();
        }
    }
};
