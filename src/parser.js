export const M3UParser = {
    // Async: yields to the browser every 2000 lines so the tab stays responsive
    async parseAsync(content) {
        if (!content) return [];
        const lines = content.split('\n');
        const channels = [];
        const channelByName = new Map();
        const CHUNK = 2000;
        let current = null;

        for (let i = 0; i < lines.length; i++) {
            const line = lines[i].trim();

            if (line.startsWith('#EXTINF:')) {
                const nameMatch  = line.match(/,(.+)$/);
                const logoMatch  = line.match(/tvg-logo="([^"]+)"/i);
                const groupMatch = line.match(/group-title="([^"]+)"/i);
                const countryMatch = line.match(/tvg-country="([^"]+)"/i);

                current = {
                    name:    nameMatch  ? nameMatch[1].trim()   : 'Unnamed',
                    logo:    logoMatch  ? logoMatch[1]          : null,
                    group:   groupMatch ? groupMatch[1].trim()  : 'Uncategorized',
                    country: countryMatch ? countryMatch[1].toUpperCase() : 'Unknown',
                    streams: [],
                    status:  'active'
                };
            } else if (line.startsWith('http') && current) {
                current.url = line;
                current.streams.push(line);

                const existing = channelByName.get(current.name);
                if (existing) {
                    if (!existing.streams.includes(line)) {
                        existing.streams.push(line);
                    }
                } else {
                    current._originalIndex = channels.length; // stamp index once
                    channels.push(current);
                    channelByName.set(current.name, current);
                }
                current = null;
            }

            // Yield to browser every CHUNK lines to avoid jank
            if (i % CHUNK === 0 && i > 0) {
                await new Promise(r => setTimeout(r, 0));
            }
        }
        return channels;
    },

    // Sync fallback for small files
    parse(content) {
        if (!content) return [];
        const lines = content.split('\n');
        const channels = [];
        const channelByName = new Map();
        let current = null;

        for (const raw of lines) {
            const line = raw.trim();
            if (line.startsWith('#EXTINF:')) {
                const nameMatch  = line.match(/,(.+)$/);
                const logoMatch  = line.match(/tvg-logo="([^"]+)"/i);
                const groupMatch = line.match(/group-title="([^"]+)"/i);
                const countryMatch = line.match(/tvg-country="([^"]+)"/i);
                current = {
                    name:    nameMatch  ? nameMatch[1].trim()  : 'Unnamed',
                    logo:    logoMatch  ? logoMatch[1]         : null,
                    group:   groupMatch ? groupMatch[1].trim() : 'Uncategorized',
                    country: countryMatch ? countryMatch[1].toUpperCase() : 'Unknown',
                    streams: [],
                    status:  'active'
                };
            } else if (line.startsWith('http') && current) {
                current.url = line;
                current.streams.push(line);

                const existing = channelByName.get(current.name);
                if (existing) {
                    if (!existing.streams.includes(line)) {
                        existing.streams.push(line);
                    }
                } else {
                    current._originalIndex = channels.length;
                    channels.push(current);
                    channelByName.set(current.name, current);
                }
                current = null;
            }
        }
        return channels;
    }
};
