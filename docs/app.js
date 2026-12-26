const $ = id => document.getElementById(id);
const names = {
    all: 'All',
    match: 'Match',
    miss: 'Miss',
    unknown: 'Unknown'
};
const reasons = {
    missing_current_bar: 'The current bar is missing.',
    gap_in_session: 'A gap in this session prevents a complete volume total.',
    incomplete_history: 'One of the five prior sessions has a gap in this window.',
    zero_baseline: 'The comparison volume is zero.',
    missing_previous_close: 'Prior close unavailable.'
};
const fmt = n => n == null ? '—' : n.toLocaleString('en-US');
const percent = n => n == null ? '—' : (n > 0 ? '+' : '') + n.toFixed(2) + '%';
const multiple = n => n == null ? '—' : n.toFixed(2) + '×';
const badge = s => '<span class="badge ' + s + '">' + names[s] + '</span>';
let tab = 'all',
    chosen = 'AURX',
    result;

function chart(e) {
    const bars = e.bars,
        prices = bars.filter(Boolean).map(b => b.close).concat(e.previous_close);
    const low = Math.min(...prices) - .05,
        high = Math.max(...prices) + .05;
    const x = i => 12 + i * 18.5,
        y = v => 14 + 137 * (high - v) / (high - low);
    let svg = '<svg id="chart" role="img" aria-label="Price and five-minute volume by session time" viewBox="0 0 510 252" font-size="11" fill="#65738b"><defs><linearGradient id="shade" x2="0" y2="1"><stop stop-color="#6254df" stop-opacity=".22"/><stop offset="1" stop-color="#6254df" stop-opacity="0"/></linearGradient></defs>';
    for (let j = 0; j < 4; j++) {
        let v = high - (high - low) * j / 3;
        svg += '<path stroke="#e9eaf2" d="M4 ' + y(v) + 'h444"/><text x="455" y="' + (y(v) + 4) + '">' + v.toFixed(2) + '</text>';
    }
    let points = [],
        peak = Math.max(1, ...bars.filter(Boolean).map(b => b.shares));

    function segment() {
        if (!points.length) return;
        let path = 'M' + points.map(p => p.join(',')).join('L'),
            last = points[points.length - 1];
        svg += '<path d="' + path + ' V162 H' + points[0][0] + ' Z" fill="url(#shade)"/><path d="' + path + '" stroke="#594cdb" fill="none" stroke-width="2.6" stroke-linejoin="round"/><circle cx="' + last[0] + '" cy="' + last[1] + '" r="4" fill="#594cdb"/>';
        points = [];
    }
    bars.forEach((b, i) => {
        if (!b) {
            segment();
            svg += '<rect x="' + (x(i) - 5) + '" y="10" width="10" height="210" fill="#ffe4b0"/>';
            return
        }
        points.push([x(i), y(b.close)]);
        let h = 47 * b.shares / peak;
        svg += '<rect x="' + (x(i) - 6) + '" y="' + (221 - h) + '" width="12" height="' + h + '" rx="2" fill="' + (b.close >= (bars[i - 1]?.close ?? e.previous_close) ? '#63bcac' : '#e7a2ac') + '"><title>' + frames[i].as_of + ' · ' + b.close + ' · ' + fmt(b.shares) + ' shares</title></rect>';
    });
    segment();
    for (const i of [0, 5, 11, 17, 23]) svg += '<text x="' + Math.max(1, x(i) - 13) + '" y="241">' + frames[i].as_of + '</text>';
    return svg + '</svg>';
}

function render() {
    const f = frames[+$('slot').value - 1],
        filters = {
            ...f.filters,
            min_change_pct: +$('pct').value,
            min_rvol: +$('vol').value,
            detail: false
        };
    const counts = {
        match: 0,
        miss: 0,
        unknown: 0
    };
    const rows = f.rows.map(r => {
        const status = r.issues.length ? 'unknown' : r.change_pct >= filters.min_change_pct && r.rvol >= filters.min_rvol ? 'match' : 'miss';
        counts[status]++;
        return {
            ...r,
            status
        };
    });
    result = {
        dataset: f.dataset,
        as_of: f.as_of,
        filters,
        counts,
        rows: rows.map(({
            evidence,
            ...rest
        }) => rest)
    };
    $('asof').textContent = f.as_of;
    $('coverage').textContent = (rows.length - counts.unknown) + ' / ' + rows.length + ' complete';
    $('tabs').innerHTML = Object.entries(names).map(([s, label]) => '<button data-tab="' + s + '" class="' + (s === tab ? 'active' : '') + '">' + label + ' ' + (counts[s] ?? rows.length) + '</button>').join('');
    const visible = rows.filter(r => tab === 'all' || tab === r.status);
    $('rows').innerHTML = visible.map(r => '<tr data-id="' + r.symbol + '" class="' + (chosen === r.symbol ? 'selected' : '') + '"><td><button>' + r.symbol + '</button></td><td>' + (r.evidence.close?.toFixed(2) ?? '—') + '</td><td class="' + (r.change_pct < 0 ? 'neg' : 'pos') + '">' + percent(r.change_pct) + '</td><td>' + multiple(r.rvol) + '</td><td>' + badge(r.status) + '</td></tr>').join('');
    if (!visible.length) {
        $('panel').innerHTML = '<h2>No symbols in this group</h2><p>Change the filters or select All.</p>';
        return
    }
    let r = visible.find(v => v.symbol === chosen) || visible[0],
        e = r.evidence;
    if (chosen !== r.symbol) {
        chosen = r.symbol;
        render();
        return
    }
    let note = r.issues.length ? r.issues.map(i => reasons[i]).join(' ') :
        'Price change ' + percent(r.change_pct) + (r.change_pct >= filters.min_change_pct ? ' meets' : ' falls below') + ' the ' + (filters.min_change_pct === -100 ? 'unrestricted' : percent(filters.min_change_pct)) + ' threshold. Relative volume ' + multiple(r.rvol) + (r.rvol >= filters.min_rvol ? ' meets' : ' falls below') + ' the ' + multiple(filters.min_rvol) + ' threshold.';
    $('panel').innerHTML = '<div class="row"><h2 id="symbol">' + r.symbol + '</h2>' + badge(r.status) + '</div><div><span id="price">' + (e.close?.toFixed(2) ?? '—') + '</span><strong class="' + (r.change_pct < 0 ? 'neg' : 'pos') + '">' + percent(r.change_pct) + '</strong></div>' + chart(e) + '<section id="evidence"><h2>Why this result?</h2><div class="stats">' + [
        ['Shares today', fmt(e.shares)],
        ['5-day mean', fmt(e.mean_shares)],
        ['Relative volume', multiple(r.rvol)]
    ].map(([k, v]) => '<div><span class="label">' + k + '</span><strong>' + v + '</strong></div>').join('') + '</div><div class="note">' + note + '</div><details><summary>Source bars &amp; same-time totals</summary><pre>' + JSON.stringify(e, null, 2) + '</pre></details></section>';
}
$('rows').onclick = e => {
    const tr = e.target.closest('tr');
    if (tr) {
        chosen = tr.dataset.id;
        render()
    }
};
$('tabs').onclick = e => {
    if (e.target.dataset.tab) {
        tab = e.target.dataset.tab;
        render()
    }
};
for (const id of ['slot', 'pct', 'vol']) $(id).oninput = render;
$('reset').onclick = () => {
    tab = 'all';
    chosen = 'AURX';
    $('slot').value = 24;
    $('pct').value = 1;
    $('vol').value = 1.3;
    render()
};
$('inspect').onclick = () => {
    $('call').textContent = JSON.stringify({
        name: 'screen_stocks',
        arguments: result.filters
    }, null, 2);
    $('response').textContent = JSON.stringify(result, null, 2);
    $('dialog').showModal()
};
$('close').onclick = () => $('dialog').close();
render();
