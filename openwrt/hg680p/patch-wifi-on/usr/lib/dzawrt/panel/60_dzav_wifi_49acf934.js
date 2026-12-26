'use strict';
// DZAWRT-WIFI v1 panel look, data auto-detected: RTL8189FS
// (black bottom) reads the dzawrt-wifi backend directly,
// bypassing netifd; normal/unknown chips keep the original
// netifd data and this exact panel appearance.
'require baseclass';
'require network';
'require rpc';
'require dzawrt.netui_49acf934 as UI';

var H = UI.h, S = null;

function g(o, m, d) {
        try { var v = o[m](); return (v == null || v === '') ? d : v; } catch (e) { return d; }
}
function lab(e, l) { e.setAttribute('data-l', l); return e; }
function band(f) {
        var n = parseFloat(f);
        if (!isFinite(n)) return '';
        if (n > 1000) n /= 1000;
        return n < 3 ? '2.4 GHz' : (n < 5.9 ? '5 GHz' : '6 GHz');
}
function mbit(r) { r = +r; return isFinite(r) && r > 0 ? (r / 1000).toFixed(r >= 100000 ? 0 : 1) + ' Mbit/s' : '-'; }

function sta(a) {
        var o = { cur: a }, nm = H('b'), av = H('span'), mac = H('div', 'dzv-mono'), sg = UI.sig(null), sgt = H('div', 'dzv-more'), rate = H('div'), btnw = H('div');
        o.el = H('div', 'dzv-row dzv-rw', [
                H('div', 'dzv-nm', [ av, nm ]),
                lab(mac, 'MAC address'),
                lab(H('div', null, [ sg, ' ', sgt ]), 'Signal / Noise'),
                lab(rate, 'RX / TX'),
                btnw
        ]);
        o.upd = function(n) {
                var mc = String(n.mac || n.bssid || '').toUpperCase(), name = '', ip = '', sgn = (n.signal != null ? +n.signal : null), lv, na, nav, x, b;
                o.cur = n;
                try { name = S.hints ? (S.hints.getHostnameByMACAddr(mc) || '') : ''; ip = S.hints ? (S.hints.getIPAddrByMACAddr(mc) || '') : ''; } catch (e) {}
                na = name || ip || mc;
                if (av.__n !== na) {
                        x = H('span', 'dzv-av', String(na).replace(/[^A-Za-z0-9]/g, '').charAt(0).toUpperCase() || '?');
                        x.style.setProperty('--h', UI.hue(mc)); x.__n = na;
                        av.parentNode.replaceChild(x, av); av = x;
                        UI.set(nm, na);
                }
                UI.set(mac, [ H('div', null, mc), ip ? H('div', 'dzv-more', ip) : null ]);
                lv = UI.sigLevel(sgn); sg.setN(lv, UI.sigColor(lv));
                UI.set(sgt, (sgn != null ? sgn + ' dBm' : '-') + (n.noise != null ? ' / ' + n.noise + ' dBm' : ''));
                UI.set(rate, [ H('div', null, [ UI.ico('down'), ' ', mbit(n.rx && n.rx.rate) ]), H('div', null, [ UI.ico('up'), ' ', mbit(n.tx && n.tx.rate) ]) ]);
                if (n.network && g(n.network, 'isClientDisconnectSupported', false)) {
                        if (!btnw.firstChild) {
                                b = H('button', { 'class': 'dzv-btn red', 'type': 'button' }, 'Kick');
                                b.addEventListener('click', function(ev) {
                                        ev.preventDefault();
                                        if (!window.confirm('Putuskan ' + (na || 'klien') + ' dari jaringan ini?')) return;
                                        b.disabled = true;
                                        Promise.resolve(o.cur.network.disconnectClient(String(o.cur.mac || o.cur.bssid), true, 5, 60000)).then(function() { b.disabled = false; }, function() { b.disabled = false; });
                                });
                                UI.set(btnw, b);
                        }
                } else UI.set(btnw, '');
        };
        return o;
}

function netBlock(n) {
        var o = { cur: n }, ssid = H('div', 'dzv-ssid'), mode = H('span', 'dzv-chip'), enc = H('span', 'dzv-chip'), st = H('span', 'dzv-chip'),
            bssid = H('div', 'dzv-mono'), list = H('div', 'dzv-list dzv-sta'), none = UI.empty('wifi', 'Belum ada klien terhubung'), cnt = H('span', 'dzv-cnt', '0');
        o.el = H('div', 'dzv-net', [
                H('div', 'dzv-hd', [ ssid, H('span', 'dzv-sp'), st, mode, enc ]),
                bssid,
                H('div', 'dzv-sub', [ UI.ico('pc'), 'Associated stations', cnt ]), none, list
        ]);
        o.upd = function(it) {
                var net = it.net, up = g(net, 'isUp', false), stas = it.stas || [], m = g(net, 'getActiveModeI18n', '') || g(net, 'getActiveMode', ''),
                    e = g(net, 'getActiveEncryption', '') || g(net, 'getI18n', '');
                o.cur = it;
                UI.set(ssid, g(net, 'getActiveSSID', '') || g(net, 'getSSID', '') || g(net, 'getActiveBSSID', '') || g(net, 'getName', '-'));
                UI.set(st, [ H('span', 'dzv-dot' + (up ? '' : ' idle')), up ? 'Aktif' : 'Nonaktif' ]);
                st.className = 'dzv-chip ' + (up ? 'ok' : '');
                UI.set(mode, [ UI.ico('wifi'), m || '-' ]);
                UI.set(enc, [ UI.ico('lock'), (e && e !== 'None' && e !== 'none') ? e : 'Open' ]);
                UI.set(bssid, 'BSSID ' + (g(net, 'getActiveBSSID', '-')));
                stas.forEach(function(a) { a.network = net; });
                UI.sync(list, stas, function(a) { return String(a.mac || a.bssid); }, sta);
                cnt.textContent = stas.length;
                none.style.display = stas.length ? 'none' : '';
        };
        return o;
}

function radio(it) {
        var o = { cur: it }, ttl = H('b'), typ = H('span', 'dzv-chip'), bnd = H('span', 'dzv-chip'), sw = H('span', 'dzv-wave'),
            ch = UI.kv('pulse', 'Channel'), cc = UI.kv('globe', 'Country Code'), tx = UI.kv('zap', 'TX Power'), br = UI.kv('clock', 'Bitrate'),
            nets = H('div');
        sw.appendChild(UI.ico('wifi'));
        o.el = H('div', 'dzv-card', [
                H('div', 'dzv-hd', [ sw, ttl, H('span', 'dzv-sp'), bnd, typ ]),
                H('div', 'dzv-kvs', [ ch.el, cc.el, tx.el, br.el ]),
                nets
        ]);
        o.upd = function(n) {
                var dev = n.dev, first = null, f, p;
                o.cur = n;
                n.nets.forEach(function(x) { if (!first && g(x.net, 'isUp', false)) first = x.net; });
                first = first || (n.nets[0] && n.nets[0].net);
                UI.set(ttl, g(dev, 'getName', '-'));
                UI.set(typ, g(dev, 'getI18n', 'Wireless'));
                f = first ? g(first, 'getFrequency', '') : '';
                UI.set(bnd, band(f) || '-');
                UI.set(ch.v, first && g(first, 'getChannel', '') !== '' ? g(first, 'getChannel', '-') + (f ? ' (' + f + ' GHz)' : '') : '-');
                UI.set(cc.v, first ? g(first, 'getCountryCode', '-') : '-');
                p = first ? g(first, 'getTXPower', null) : null;
                UI.set(tx.v, p != null ? (+p).toFixed(2) + ' dBm' : '-');
                p = first ? g(first, 'getBitRate', null) : null;
                UI.set(br.v, p ? p + ' Mbit/s' : '-');
                UI.sync(nets, n.nets, function(x) { return String(g(x.net, 'getName', '') || g(x.net, 'getIfname', '') || x.idx); }, netBlock);
        };
        return o;
}

function build() {
        UI.css();
        var u = { hints: null, at: Date.now() };
        u.grid = H('div', 'dzv-grid');
        u.none = UI.empty('wifi', 'Tidak ada perangkat Wi-Fi');
        u.root = H('div', 'dzv', [ u.grid, u.none ]);
        return u;
}

function update(u, d) {
        var devs = d[0] || [], nets = d[1] || [], assoc = d[3] || [], items;
        u.hints = d[2];
        items = devs.map(function(dev) {
                var name = g(dev, 'getName', ''), list = [];
                nets.forEach(function(net, i) {
                        if (g(net, 'getWifiDeviceName', '') !== name) return;
                        list.push({ net: net, idx: i, stas: Array.isArray(assoc[i]) ? assoc[i] : [] });
                });
                return { key: name, dev: dev, nets: list };
        });
        UI.sync(u.grid, items, function(i) { return i.key; }, radio);
        u.none.style.display = items.length ? 'none' : '';
}

return baseclass.extend({
        title: _('Wireless'),

        load: function() {
                var stock = function() {
                        return Promise.all([
                                network.getWifiDevices(),
                                network.getWifiNetworks(),
                                L.resolveDefault(network.getHostHints(), null)
                        ]).then(function(d) {
                                return Promise.all((d[1] || []).map(function(n) {
                                        return g(n, 'isUp', false) ? L.resolveDefault(n.getAssocList(), []) : Promise.resolve([]);
                                })).then(function(a) { return [ d[0], d[1], d[2], a ]; });
                        });
                };
                var callStatus = rpc.declare({ object: 'dzawrt-wifi', method: 'status', expect: {} });
                return L.resolveDefault(callStatus(), null).then(function(st) {
                        if (!st || st.chip !== 'rtl8189fs') return stock();
                        var staMode = st.mode === 'sta';
                        var ssid = st.ssid || (st.config && (staMode ? st.config.sta_ssid : st.config.ap_ssid)) || '-';
                        var enc = (st.config && (staMode ? st.config.sta_encryption : st.config.ap_encryption)) || 'none';
                        var freq = st.freq ? (+st.freq > 1000 ? (+st.freq / 1000) : +st.freq) : 2.427;
                        var tx = parseFloat(st.txpower);
                        var net = {
                                isUp: function() { return !!st.active; },
                                getActiveModeI18n: function() { return staMode ? 'Client' : 'Access Point'; },
                                getActiveMode: function() { return staMode ? 'sta' : 'ap'; },
                                getActiveEncryption: function() { return enc; },
                                getI18n: function() { return enc; },
                                getActiveSSID: function() { return ssid; },
                                getSSID: function() { return ssid; },
                                getActiveBSSID: function() { return st.bssid || '-'; },
                                getName: function() { return 'wlan0'; },
                                getIfname: function() { return 'wlan0'; },
                                getWifiDeviceName: function() { return 'radio0'; },
                                getFrequency: function() { return freq; },
                                getChannel: function() { return st.channel || ''; },
                                getCountryCode: function() { return 'ID'; },
                                getTXPower: function() { return isFinite(tx) ? tx : null; },
                                getBitRate: function() { return null; },
                                isClientDisconnectSupported: function() { return false; }
                        };
                        var dev = {
                                getName: function() { return 'radio0'; },
                                getI18n: function() { return 'RTL8189FS (DzaWrt)'; }
                        };
                        var stas = staMode
                                ? (st.sta && st.sta.bssid ? [{ mac: st.sta.bssid, signal: st.sta.signal }] : [])
                                : (st.stations || []).map(function(s) {
                                        return { mac: s.mac, signal: s.signal };
                                  });
                        return L.resolveDefault(network.getHostHints(), null)
                                .then(function(h) { return [ [dev], [net], h, [stas] ]; });
                }).catch(function() { return stock(); });
        },

        render: function(data) {
                if (!S) S = build();
                try { update(S, data || []); } catch (e) { if (window.console) console.error('DzaWrt wireless:', e); }
                return S.root;
        }
});
