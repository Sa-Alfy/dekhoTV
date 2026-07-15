import assert from 'assert';
import { M3UParser } from '../src/parser.js';

async function runTests() {
    console.log("Running M3UParser tests...");

    const sampleM3U = `
#EXTM3U
#EXTINF:-1 tvg-logo="http://example.com/logo.png" group-title="Entertainment" tvg-country="US",HBO
http://stream.example.com/hbo1.m3u8
#EXTINF:-1 tvg-logo="http://example.com/logo.png" group-title="Entertainment" tvg-country="US",HBO
http://stream.example.com/hbo2.m3u8
#EXTINF:-1 tvg-logo="http://example.com/logo2.png" group-title="News" tvg-country="UK",CNN
http://stream.example.com/cnn.m3u8
`;

    // Test parse (sync)
    const channelsSync = M3UParser.parse(sampleM3U);
    assert.strictEqual(channelsSync.length, 2, "Should parse exactly 2 unique channels");
    
    const hboSync = channelsSync.find(c => c.name === "HBO");
    assert.ok(hboSync, "HBO channel should exist");
    assert.strictEqual(hboSync.streams.length, 2, "HBO should have 2 streams merged");
    assert.strictEqual(hboSync.streams[0], "http://stream.example.com/hbo1.m3u8");
    assert.strictEqual(hboSync.streams[1], "http://stream.example.com/hbo2.m3u8");
    assert.strictEqual(hboSync.url, "http://stream.example.com/hbo1.m3u8", "Default url should be the first stream");

    const cnnSync = channelsSync.find(c => c.name === "CNN");
    assert.ok(cnnSync, "CNN channel should exist");
    assert.strictEqual(cnnSync.streams.length, 1, "CNN should have 1 stream");

    // Test parseAsync (async)
    const channelsAsync = await M3UParser.parseAsync(sampleM3U);
    assert.strictEqual(channelsAsync.length, 2, "Should parse exactly 2 unique channels async");
    
    const hboAsync = channelsAsync.find(c => c.name === "HBO");
    assert.ok(hboAsync, "HBO channel should exist async");
    assert.strictEqual(hboAsync.streams.length, 2, "HBO should have 2 streams merged async");

    console.log("All M3UParser tests passed successfully!");
}

runTests().catch(err => {
    console.error("Test failed:", err);
    process.exit(1);
});
