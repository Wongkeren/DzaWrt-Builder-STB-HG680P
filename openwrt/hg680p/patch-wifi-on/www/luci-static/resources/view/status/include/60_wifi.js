'use strict';
'require baseclass';
'require rpc';
'require poll';
'require network';

// Override of the stock LuCI status overview Wireless include,
// with variant auto-detection from the dzawrt-wifi backend:
//  - RTL8189FS (black bottom): UCI wireless is disabled by design
//    (the netifd sequence hangs the vendor driver), so show the
//    direct hostapd AP data from dzawrt-wifi.
//  - RTL8188FU (white bottom): show the stock netifd wireless
//    data as usual.
const callStatus = rpc.declare({
	object: 'dzawrt-wifi',
	method: 'status',
	expect: { }
});

function row(label, value) {
	return E('div', { 'class': 'tr' }, [
		E('div', { 'class': 'td left', 'width': '33%' }, [ label ]),
		E('div', { 'class': 'td left' }, [ value ])
	]);
}

function renderDirect(st) {
	st = st || {};
	const active = !!st.active;
	const mode = st.mode === 'sta' ? 'Client' : 'Access Point';
	const ssid = st.ssid || (st.sta && st.sta.ssid) ||
		(st.config && (st.mode === 'sta' ? st.config.sta_ssid : st.config.ap_ssid)) || '-';
	const stations = Array.isArray(st.stations) ? st.stations : [];

	const head = E('div', { 'class': 'tr' }, [
		E('div', { 'class': 'td left', 'width': '33%' }, [
			E('strong', {}, [ ssid ])
		]),
		E('div', { 'class': 'td left' }, [
			active ? _('AKTIF') : _('NONAKTIF'), ' · ', mode
		])
	]);

	const body = [
		row(_('Channel'), st.channel ? String(st.channel) : '-'),
		row(_('BSSID'), st.bssid || '-'),
		row(_('TX Power'), st.txpower || '-')
	];

	if (st.mode === 'sta') {
		body.push(row(_('IP Address'),
			(st.sta && st.sta.ip) || '-'));
		body.push(row(_('Signal'),
			(st.sta && st.sta.signal) ? st.sta.signal + ' dBm' : '-'));
	} else {
		body.push(row(_('Associated stations'),
			String(stations.length)));
		stations.forEach(function(s) {
			body.push(row(s.hostname || s.mac || '-',
				[ s.ip, s.mac,
				  s.signal ? s.signal + ' dBm' : null
				].filter(Boolean).join(' · ')));
		});
	}

	return E('div', { 'class': 'table' }, [ head ].concat(body));
}

function renderStock(devices) {
	const rows = [];
	(devices || []).forEach(function(dev) {
		const nets = dev.getWifiNetworks ? dev.getWifiNetworks() : [];
		if (!nets.length) {
			rows.push(row(dev.getName(), _('NONAKTIF')));
			return;
		}
		nets.forEach(function(net) {
			rows.push(E('div', { 'class': 'tr' }, [
				E('div', { 'class': 'td left', 'width': '33%' }, [
					E('strong', {}, [ net.getSSID() || '-' ])
				]),
				E('div', { 'class': 'td left' }, [
					net.isUp() ? _('AKTIF') : _('NONAKTIF'),
					' · ', net.getMode() || '-'
				])
			]));
			rows.push(row(_('Channel'),
				net.getChannel() ? String(net.getChannel()) : '-'));
			rows.push(row(_('BSSID'), net.getBSSID() || '-'));
			const assoc = net.getAssocList ? net.getAssocList() : [];
			rows.push(row(_('Associated stations'),
				String(assoc.length)));
			assoc.forEach(function(a) {
				rows.push(row(a.macaddr || '-',
					a.signal ? a.signal + ' dBm' : '-'));
			});
		});
	});
	if (!rows.length)
		rows.push(row(_('Wireless'), _('NONAKTIF')));
	return E('div', { 'class': 'table' }, rows);
}

function loadData() {
	return callStatus().catch(function() { return {}; })
		.then(function(st) {
			if (st && st.chip === 'rtl8188fu') {
				return network.getWifiDevices()
					.then(function(devices) {
						return { stock: devices };
					}).catch(function() {
						return { direct: st };
					});
			}
			return { direct: st };
		});
}

return baseclass.extend({
	title: _('Wireless'),

	load: loadData,

	render: function(data) {
		const node = E('div', {}, [
			data && data.stock ? renderStock(data.stock)
			                   : renderDirect(data && data.direct)
		]);
		poll.add(function() {
			return loadData().then(function(next) {
				node.replaceChildren(
					next.stock ? renderStock(next.stock)
					           : renderDirect(next.direct));
			}).catch(function() { });
		}, 5);
		return node;
	}
});
