'use strict';
'require view';
'require rpc';
'require poll';

const callStatus = rpc.declare({
	object: 'dzawrt-wifi',
	method: 'status',
	expect: { }
});

return view.extend({
	handleSaveApply: null,
	handleSave: null,
	handleReset: null,

	load() {
		return callStatus().catch(() => ({}));
	},

	render(status) {
		const rows = E('tbody');
		const table = E('table', { 'class': 'table' }, [
			E('tr', { 'class': 'tr table-titles' }, [
				E('th', { 'class': 'th' }, _('Status')),
				E('th', { 'class': 'th' }, _('SSID')),
				E('th', { 'class': 'th' }, _('Channel')),
				E('th', { 'class': 'th' }, _('Client'))
			]),
			rows
		]);

		const update = (s) => {
			rows.replaceChildren(E('tr', { 'class': 'tr' }, [
				E('td', { 'class': 'td' }, s.active ? _('Aktif (hostapd langsung)') : _('Tidak aktif')),
				E('td', { 'class': 'td' }, s.ssid || '-'),
				E('td', { 'class': 'td' }, s.channel || '-'),
				E('td', { 'class': 'td' }, String(s.clients || 0) +
					((s.stations && s.stations.length) ? ' (' + s.stations.join(', ') + ')' : ''))
			]));
		};

		update(status || {});
		poll.add(() => callStatus().then(update).catch(() => {}));

		return E('div', {}, [
			E('h2', {}, _('WiFi DzaWrt')),
			E('div', { 'class': 'cbi-map-descr' },
				_('AP internal HG680P dijalankan hostapd langsung, bukan netifd. ' +
				  'Menu Wireless bawaan menampilkan radio disabled; itu benar dan jangan di-enable.')),
			table
		]);
	}
});
