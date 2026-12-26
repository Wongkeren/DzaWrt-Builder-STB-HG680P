'use strict';
'require view';
'require rpc';
'require poll';
'require ui';

const callStatus = rpc.declare({
	object: 'dzawrt-wifi',
	method: 'status',
	expect: { }
});
const callScan = rpc.declare({
	object: 'dzawrt-wifi',
	method: 'scan',
	expect: { }
});
const callSetAp = rpc.declare({
	object: 'dzawrt-wifi',
	method: 'set_ap',
	params: [ 'ssid', 'channel', 'encryption', 'key', 'htmode', 'txpower', 'max_sta', 'isolate', 'hidden', 'country', 'sched_enabled', 'sched_off', 'sched_on' ],
	expect: { }
});
const callSetSta = rpc.declare({
	object: 'dzawrt-wifi',
	method: 'set_sta',
	params: [ 'ssid', 'encryption', 'key', 'interface', 'channel' ],
	expect: { }
});
const callSetMode = rpc.declare({
	object: 'dzawrt-wifi',
	method: 'set_mode',
	params: [ 'mode' ],
	expect: { }
});
const callClientAction = rpc.declare({
	object: 'dzawrt-wifi',
	method: 'client_action',
	params: [ 'mac', 'action' ],
	expect: { }
});
const callSetEnabled = rpc.declare({
	object: 'dzawrt-wifi',
	method: 'set_enabled',
	params: [ 'enabled' ],
	expect: { }
});


const DZ_CSS = `
@keyframes dz-in { from { opacity: 0; transform: translateY(14px); } to { opacity: 1; transform: none; } }
@keyframes dz-pulse { 0% { box-shadow: 0 0 0 0 rgba(46,204,113,.55); } 70% { box-shadow: 0 0 0 10px rgba(46,204,113,0); } 100% { box-shadow: 0 0 0 0 rgba(46,204,113,0); } }
@keyframes dz-spin { to { transform: rotate(360deg); } }
.dz-loading { display:none; align-items:center; gap:12px; border-radius:14px;
  padding:14px 18px; margin-bottom:16px; color:#fff !important; font-weight:700;
  background:linear-gradient(120deg,#1565c0,#6a1b9a); box-shadow:0 8px 22px rgba(21,101,192,.35); }
.dz-loading.on { display:flex; }
.dz-spinner { width:26px; height:26px; flex:0 0 26px; border-radius:50%;
  border:4px solid rgba(255,255,255,.35); border-top-color:#fff;
  animation:dz-spin .8s linear infinite; }
@keyframes dz-shine { from { background-position: 0% 50%; } to { background-position: 200% 50%; } }
.dz-wrap { animation: dz-in .45s ease both; }
.dz-hero { border-radius: 14px; padding: 18px 20px; color: #fff; margin-bottom: 16px;
  background: linear-gradient(120deg,#0f9b8e,#1976d2,#7b1fa2,#0f9b8e); background-size: 200% 200%;
  animation: dz-shine 9s linear infinite; box-shadow: 0 8px 22px rgba(25,118,210,.35); }
.dz-hero h2 { color: #fff; margin: 0 0 4px; font-size: 26px; text-shadow: 0 2px 6px rgba(0,0,0,.35); }
.dz-hero p { margin: 0; opacity: .92; }
.dz-dot { display: inline-block; width: 11px; height: 11px; border-radius: 50%;
  background: #2ecc71; margin-right: 7px; vertical-align: middle; animation: dz-pulse 1.8s infinite; }
.dz-dot.off { background: #e74c3c; animation: none; box-shadow: 0 0 0 3px rgba(231,76,60,.25); }
.dz-card { background: linear-gradient(180deg,#ffffff,#f2f7fb); border: 1px solid #d7e5f0;
  border-radius: 14px; padding: 14px 18px 16px; margin-bottom: 16px;
  box-shadow: 0 4px 14px rgba(21,60,90,.10), inset 0 1px 0 #fff;
  animation: dz-in .5s ease both; }
.dz-card:nth-of-type(2) { animation-delay: .06s; } .dz-card:nth-of-type(3) { animation-delay: .12s; }
.dz-card:nth-of-type(4) { animation-delay: .18s; } .dz-card:nth-of-type(5) { animation-delay: .24s; }
.dz-card, .dz-card * { color: #10243e !important; }
.dz-card h3 { margin: 2px 0 10px; color: #0d47a1 !important; font-weight: 800;
  text-shadow: 0 1px 0 #fff; }
.dz-card .cbi-value-title, .dz-card label, .dz-card .th, .dz-card th {
  color: #10243e !important; font-weight: 700; }
.dz-card .cbi-map-descr, .dz-card p { color: #263f5c !important; }
.dz-card .table .td, .dz-card .table td { color: #10243e !important; }
.dz-card input[type=text], .dz-card input[type=password], .dz-card select {
  background: #ffffff !important; color: #10243e !important;
  border: 1px solid #90a9c4 !important; }
.dz-card .dz-btn, .dz-card .dz-btn * { color: #ffffff !important; }
.dz-card .dz-state.on { color: #1b5e20 !important; }
.dz-card .dz-state.off { color: #b71c1c !important; }
.dz-card .table { border-radius: 10px; overflow: hidden; }
.dz-card .table .tr:nth-child(even) { background: #eef5fb; }
.dz-card .table .tr { transition: background .2s; }
.dz-card .table .tr:hover { background: #dceefb; }
.dz-btn { border: none !important; border-radius: 10px !important; color: #fff !important;
  font-weight: 600; padding: 8px 18px !important; cursor: pointer;
  background: linear-gradient(180deg,#42a5f5,#1976d2) !important;
  box-shadow: 0 4px 0 #0d47a1, 0 7px 14px rgba(25,118,210,.4) !important;
  transition: transform .12s, box-shadow .12s, filter .12s; }
.dz-btn:hover { filter: brightness(1.12); transform: translateY(-2px);
  box-shadow: 0 6px 0 #0d47a1, 0 10px 18px rgba(25,118,210,.45) !important; }
.dz-btn:active { transform: translateY(3px);
  box-shadow: 0 1px 0 #0d47a1, 0 3px 8px rgba(25,118,210,.4) !important; }
.dz-btn:disabled { opacity: .55; cursor: wait; transform: none; }
.dz-btn.dz-eye { padding: 6px 12px !important; white-space: nowrap; }
.dz-btn.green { background: linear-gradient(180deg,#66bb6a,#2e7d32) !important;
  box-shadow: 0 4px 0 #1b5e20, 0 7px 14px rgba(46,125,50,.4) !important; }
.dz-btn.green:hover { box-shadow: 0 6px 0 #1b5e20, 0 10px 18px rgba(46,125,50,.45) !important; }
.dz-btn.green:active { box-shadow: 0 1px 0 #1b5e20, 0 3px 8px rgba(46,125,50,.4) !important; }
.dz-btn.purple { background: linear-gradient(180deg,#ba68c8,#7b1fa2) !important;
  box-shadow: 0 4px 0 #4a148c, 0 7px 14px rgba(123,31,162,.4) !important; }
.dz-btn.purple:hover { box-shadow: 0 6px 0 #4a148c, 0 10px 18px rgba(123,31,162,.45) !important; }
.dz-btn.purple:active { box-shadow: 0 1px 0 #4a148c, 0 3px 8px rgba(123,31,162,.4) !important; }
.dz-btn.orange { background: linear-gradient(180deg,#ffb74d,#ef6c00) !important;
  box-shadow: 0 4px 0 #bf360c, 0 7px 14px rgba(239,108,0,.4) !important; }
.dz-btn.orange:hover { box-shadow: 0 6px 0 #bf360c, 0 10px 18px rgba(239,108,0,.45) !important; }
.dz-btn.orange:active { box-shadow: 0 1px 0 #bf360c, 0 3px 8px rgba(239,108,0,.4) !important; }
.dz-btn.red { background: linear-gradient(180deg,#ef5350,#c62828) !important;
  box-shadow: 0 4px 0 #7f0000, 0 7px 14px rgba(198,40,40,.4) !important; }
.dz-btn.red:hover { box-shadow: 0 6px 0 #7f0000, 0 10px 18px rgba(198,40,40,.45) !important; }
.dz-btn.red:active { box-shadow: 0 1px 0 #7f0000, 0 3px 8px rgba(198,40,40,.4) !important; }
.dz-state { font-weight: 800; letter-spacing: .06em; }
.dz-state.on { color: #2e7d32; } .dz-state.off { color: #c62828; }
.dz-card input[type=text], .dz-card input[type=password], .dz-card select {
  border-radius: 8px !important; transition: box-shadow .2s, border-color .2s; }
.dz-card input:focus, .dz-card select:focus {
  border-color: #1976d2 !important; box-shadow: 0 0 0 3px rgba(25,118,210,.25) !important; outline: none; }
`;

function field(label, input) {
	return E('div', { 'class': 'cbi-value' }, [
		E('label', { 'class': 'cbi-value-title' }, label),
		E('div', { 'class': 'cbi-value-field' }, input)
	]);
}

// Password input with a show/hide (eye) toggle button.
function passwordField(input) {
	const toggle = E('button', { 'class': 'btn dz-btn dz-eye',
		'type': 'button', 'aria-label': _('Lihat password'),
		'title': _('Lihat/sembunyikan password') }, _('Lihat'));
	toggle.addEventListener('click', () => {
		const show = input.type === 'password';
		input.type = show ? 'text' : 'password';
		toggle.textContent = show ? _('Sembunyi') : _('Lihat');
		toggle.setAttribute('aria-label',
			show ? _('Sembunyikan password') : _('Lihat password'));
		input.focus();
	});
	return E('div', { 'style': 'display:flex;gap:8px;align-items:center' },
		[ input, toggle ]);
}

return view.extend({
	handleSaveApply: null,
	handleSave: null,
	handleReset: null,

	load() {
		return callStatus().catch(() => ({}));
	},

	render(status) {
		status = status || {};
		const cfg = status.config || {};

		const ENC_OPTIONS = [
			[ 'none', _('Terbuka (tanpa password)') ],
			[ 'psk', 'WPA-PSK' ],
			[ 'psk2', 'WPA2-PSK' ],
			[ 'psk-mixed', _('WPA/WPA2-PSK campuran') ],
			[ 'sae', 'WPA3-SAE' ],
			[ 'sae-mixed', _('WPA2/WPA3 campuran') ],
			[ 'wep', 'WEP' ]
		];
		const encLabel = (v) => {
			const hit = ENC_OPTIONS.filter((o) => o[0] === v)[0];
			return hit ? hit[1] : (v || '-');
		};
		const encSelect = (current) => E('select',
			{ 'class': 'cbi-input-select' },
			ENC_OPTIONS.map((o) => E('option', { 'value': o[0],
				'selected': (current || 'none') === o[0] ? '' : null }, o[1])));

		let wifiEnabled = cfg.enabled !== false;
		let waitingFor = null, waitingSince = 0;
		const loadingBox = E('div', { 'class': 'dz-loading' }, [
			E('span', { 'class': 'dz-spinner' }),
			E('span', { 'class': 'dz-loading-text' }, '')
		]);
		const startLoading = (mode, text) => {
			waitingFor = mode; waitingSince = Date.now();
			loadingBox.querySelector('.dz-loading-text').textContent = text;
			loadingBox.classList.add('on');
		};
		const stopLoading = (text, isError) => {
			waitingFor = null;
			loadingBox.classList.remove('on');
			if (text)
				ui.addNotification(null, E('p', text), isError ? 'error' : 'info');
		};
		const toggleBtn = E('button', { 'class': 'btn dz-btn' });
		const paintToggle = () => {
			toggleBtn.textContent = wifiEnabled
				? _('Disable WiFi') : _('Enable WiFi');
			toggleBtn.className = 'btn dz-btn ' +
				(wifiEnabled ? 'red' : 'green');
		};
		paintToggle();
		toggleBtn.addEventListener('click', () => {
			const target = !wifiEnabled;
			if (!target && !confirm(_('WiFi dimatikan dan tetap mati sesudah reboot, sampai di-Enable lagi. Lanjut?')))
				return;
			toggleBtn.disabled = true;
			callSetEnabled(target).then((r) => {
				if (r && r.error) {
					ui.addNotification(null, E('p', r.error), 'error');
				} else {
					wifiEnabled = target;
					paintToggle();
					ui.addNotification(null, E('p', target
						? _('WiFi diaktifkan.')
						: _('WiFi dinonaktifkan.')), 'info');
				}
			}).catch((e) => ui.addNotification(null, E('p', String(e)), 'error'))
			.finally(() => { toggleBtn.disabled = false; });
		});

		const statusHead = E('tr', { 'class': 'tr table-titles' });
		const statusBody = E('tbody');
		const clientBody = E('tbody');
		const blockedBody = E('tbody', { 'class': 'tbody' });
		const scanBody = E('tbody');

		const update = (s) => {
			s = s || {};
			if (waitingFor) {
				const done = s.active && s.mode === waitingFor &&
					(waitingFor !== 'sta' || (s.sta && s.sta.connected && s.sta.ip));
				if (done)
					stopLoading(waitingFor === 'sta'
						? _('Client terhubung, IP ') + s.sta.ip
						: _('AP aktif, SSID ') + (s.ssid || ''));
				else if (Date.now() - waitingSince > 90000)
					stopLoading(_('Belum terhubung dalam 90 detik. Cek Status di bawah; bila gagal, AP menyala lagi otomatis.'), true);
			}
			if (typeof s.enabled === 'boolean' && !toggleBtn.disabled) {
				wifiEnabled = s.enabled;
				paintToggle();
			}
			const modeText = s.mode === 'sta'
				? _('Client jalur sendiri') + (s.sta && s.sta.connected
					? ' — ' + (s.sta.ssid || s.ssid || '-')
					: ' — ' + _('belum terhubung'))
					+ (s.sta && s.sta.interface
						? ' (' + s.sta.interface + ')' : '')
				: 'AP';
			statusHead.replaceChildren.apply(statusHead,
				[ _('Status'), _('Mode'), _('SSID'), _('Channel'),
				  _('Client'), _('IP client mode') ]
					.map((h) => E('th', { 'class': 'th' }, h)));
			const cells = [
				E('td', { 'class': 'td' }, [
					E('span', { 'class': 'dz-dot' + (s.active ? '' : ' off') }),
					E('span', { 'class': 'dz-state ' +
						(s.active ? 'on' : 'off') },
						s.active ? _('AKTIF') : _('NONAKTIF'))
				]),
				E('td', { 'class': 'td' }, modeText),
				E('td', { 'class': 'td' }, s.ssid || (s.sta && s.sta.ssid) || '-'),
				E('td', { 'class': 'td' }, s.channel || '-'),
				E('td', { 'class': 'td' }, String(s.clients || 0))
			];
			cells.push(E('td', { 'class': 'td' },
				(s.mode === 'sta' && s.sta && s.sta.ip)
					? s.sta.ip : '-'));
			const rows = [ E('tr', { 'class': 'tr' }, cells) ];
			if (s.lan && s.lan.conflict) {
				rows.push(E('tr', { 'class': 'tr' }, [
					E('td', { 'class': 'td', 'colspan': '6' },
						_('Peringatan: subnet LAN sama dengan WiFi tujuan, internet client bisa macet. Ganti subnet LAN sendiri di Network > Interfaces > lan (mis. 192.168.2.1), lalu sambung ulang client.'))
				]));
			}
			statusBody.replaceChildren.apply(statusBody, rows);
			const stations = s.stations || [];
			const actBtn = (label, mac, action, confirmText) => {
				const b = E('button', { 'class': 'btn dz-btn ' +
					(action === 'kick' ? 'orange' : 'red') }, label);
				b.addEventListener('click', () => {
					if (!window.confirm(confirmText)) return;
					b.disabled = true;
					callClientAction(mac, action).then((r) => {
						if (r && r.error)
							ui.addNotification(null, E('p', r.error), 'error');
						else
							ui.addNotification(null, E('p',
								action === 'kick' ? _('Client didepak.') :
								action === 'block' ? _('Client diblokir, AP dimulai ulang.') :
								_('Blokir dibuka, AP dimulai ulang.')), 'info');
					}).catch((e) => ui.addNotification(null, E('p', String(e)), 'error'))
					.finally(() => { b.disabled = false; });
				});
				return b;
			};
			clientBody.replaceChildren.apply(clientBody,
				stations.length ? stations.map((st) =>
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td' }, st.hostname || '-'),
						E('td', { 'class': 'td' }, st.ip || '-'),
						E('td', { 'class': 'td' }, st.mac || '-'),
						E('td', { 'class': 'td' },
							st.signal ? st.signal + ' dBm' : '-'),
						E('td', { 'class': 'td' }, [
							actBtn(_('Depak'), st.mac, 'kick',
								_('Depak client ini? Dia bisa sambung lagi.')),
							' ',
							actBtn(_('Blokir'), st.mac, 'block',
								_('Blokir client ini? Dia tidak bisa sambung lagi sampai blokir dibuka. AP dimulai ulang.'))
						])
					])) : [ E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td', 'colspan': '5' },
							_('Tidak ada client terhubung'))
					]) ]);
			const blocked = s.blocked || [];
			blockedBody.replaceChildren.apply(blockedBody,
				blocked.length ? blocked.map((mac) =>
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td' }, mac),
						E('td', { 'class': 'td' },
							actBtn(_('Buka blokir'), mac, 'unblock',
								_('Buka blokir client ini? AP dimulai ulang.')))
					])) : [ E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td', 'colspan': '2' },
							_('Tidak ada client diblokir'))
					]) ]);
		};

		// --- AP settings ---
		const apSsid = E('input', { 'type': 'text', 'class': 'cbi-input-text',
			'maxlength': '32', 'value': cfg.ap_ssid || 'DzaWrt' });
		const apChannel = E('select', { 'class': 'cbi-input-select' },
			Array.from({ length: 13 }, (_, i) => String(i + 1)).map((ch) =>
				E('option', { 'value': ch,
					'selected': String(cfg.ap_channel || '6') === ch ? '' : null }, ch)));
		const apHtmode = E('select', { 'class': 'cbi-input-select' }, [
			E('option', { 'value': 'ht20',
				'selected': cfg.ap_htmode !== 'ht40' ? '' : null },
				_('HT20 (stabil, bawaan)')),
			E('option', { 'value': 'ht40',
				'selected': cfg.ap_htmode === 'ht40' ? '' : null },
				_('HT40 (lebih kencang, uji, perlu reboot)'))
		]);
		const apTxpower = E('select', { 'class': 'cbi-input-select' },
			[ [ '0', _('Otomatis (bawaan)') ], [ '5', '5 dBm' ], [ '10', '10 dBm' ],
			  [ '15', '15 dBm' ], [ '20', '20 dBm (maks)' ] ].map((o) =>
				E('option', { 'value': o[0],
					'selected': String(cfg.ap_txpower || '0') === o[0] ? '' : null }, o[1])));
		const apMaxSta = E('input', { 'type': 'number', 'class': 'cbi-input-text',
			'min': '1', 'max': '32', 'value': cfg.ap_max_sta || '8' });
		const apIsolate = E('input', { 'type': 'checkbox',
			'checked': cfg.ap_isolate === '1' ? '' : null });
		const apHidden = E('input', { 'type': 'checkbox',
			'checked': cfg.ap_hidden === '1' ? '' : null });
		const apCountry = E('select', { 'class': 'cbi-input-select' },
			[ [ 'ID', 'ID - Indonesia' ], [ 'MY', 'MY - Malaysia' ],
			  [ 'SG', 'SG - Singapura' ], [ 'TH', 'TH - Thailand' ],
			  [ 'PH', 'PH - Filipina' ], [ 'VN', 'VN - Vietnam' ],
			  [ 'BN', 'BN - Brunei' ], [ 'AU', 'AU - Australia' ],
			  [ 'JP', 'JP - Jepang' ], [ 'KR', 'KR - Korea' ],
			  [ 'CN', 'CN - Tiongkok' ], [ 'HK', 'HK - Hong Kong' ],
			  [ 'TW', 'TW - Taiwan' ], [ 'IN', 'IN - India' ],
			  [ 'GB', 'GB - Inggris' ], [ 'DE', 'DE - Jerman' ],
			  [ 'US', 'US - Amerika' ], [ '00', '00 - Dunia' ] ].map((o) =>
				E('option', { 'value': o[0],
					'selected': (cfg.ap_country || 'ID') === o[0] ? '' : null }, o[1])));
		const schedEnabled = E('input', { 'type': 'checkbox',
			'checked': cfg.sched_enabled === '1' ? '' : null });
		const schedOff = E('input', { 'type': 'time', 'class': 'cbi-input-text',
			'value': cfg.sched_off || '23:00' });
		const schedOn = E('input', { 'type': 'time', 'class': 'cbi-input-text',
			'value': cfg.sched_on || '05:00' });
		const apEnc = encSelect(cfg.ap_encryption);
		const apKey = E('input', { 'type': 'password', 'class': 'cbi-input-password',
			'placeholder': cfg.ap_has_key ? _('(password tersimpan, kosongkan bila tidak diganti)') : '' });

		const applyAp = E('button', { 'class': 'btn dz-btn green' },
			_('Simpan & aktifkan AP'));
		applyAp.addEventListener('click', () => {
			applyAp.disabled = true;
			startLoading('ap', _('Mengaktifkan AP... menunggu SSID ') + apSsid.value + _(' muncul'));
			callSetAp(apSsid.value, parseInt(apChannel.value, 10),
				apEnc.value, apKey.value, apHtmode.value,
				parseInt(apTxpower.value, 10), parseInt(apMaxSta.value, 10) || 8,
				apIsolate.checked, apHidden.checked,
				(apCountry.value || 'ID').toUpperCase(),
				schedEnabled.checked, schedOff.value, schedOn.value).then((r) => {
				if (r && r.error)
					stopLoading(r.error, true);
			}).catch((e) => ui.addNotification(null, E('p', String(e)), 'error'))
			.finally(() => { applyAp.disabled = false; });
		});

		// --- Client (station) settings ---
		const staSsid = E('input', { 'type': 'text', 'class': 'cbi-input-text',
			'maxlength': '32', 'value': cfg.sta_ssid || '' });
		const staEnc = encSelect(cfg.sta_encryption);
		const staKey = E('input', { 'type': 'password', 'class': 'cbi-input-password',
			'placeholder': cfg.sta_has_key ? _('(password tersimpan, kosongkan bila tidak diganti)') : '' });

		const staIface = E('input', { 'type': 'text', 'class': 'cbi-input-text',
			'maxlength': '15', 'value': cfg.sta_interface || 'wwan' });
		const staChannel = E('input', { 'type': 'text', 'class': 'cbi-input-text',
			'maxlength': '2', 'value': cfg.sta_channel || '',
			'placeholder': _('otomatis') });

		// Two-step flow like stock Join Network: pick SSID, fill
		// password + interface name, review, then confirm.
		const confirmBox = E('div', { 'class': 'cbi-map-descr',
			'style': 'display:none' });
		const confirmSta = E('button', { 'class': 'btn dz-btn green',
			'style': 'display:none' }, _('Konfirmasi sambungkan'));
		const cancelSta = E('button', { 'class': 'btn dz-btn orange',
			'style': 'display:none' }, _('Batal'));
		const connectSta = E('button', { 'class': 'btn dz-btn purple' },
			_('Sambungkan sebagai client'));
		connectSta.addEventListener('click', () => {
			const iface = (staIface.value || '').trim();
			if (!staSsid.value.trim()) {
				ui.addNotification(null, E('p',
					_('Pilih atau isi SSID tujuan dulu.')), 'error');
				return;
			}
			if (!/^[A-Za-z][A-Za-z0-9_]{0,14}$/.test(iface) ||
			    iface === 'lan' || iface === 'loopback') {
				ui.addNotification(null, E('p',
					_('Nama interface tidak valid: awali huruf, huruf/angka/underscore, maks 15, bukan lan/loopback.')), 'error');
				staIface.focus();
				return;
			}
			confirmBox.textContent = _('Konfirmasi: mode AP dimatikan, STB menyambung sebagai client ke SSID "') +
				staSsid.value + _('" (') + encLabel(staEnc.value) +
				_(') dengan interface "') + iface +
				_('" jalur sendiri bypass netifd seperti AP (wpa_supplicant + udhcpc + NAT sendiri; interface hanya data tampilan). Bila gagal dalam 60 detik, STB otomatis kembali ke mode AP dan interface client dihapus.');
			confirmBox.style.display = '';
			confirmSta.style.display = '';
			cancelSta.style.display = '';
			connectSta.style.display = 'none';
		});
		cancelSta.addEventListener('click', () => {
			confirmBox.style.display = 'none';
			confirmSta.style.display = 'none';
			cancelSta.style.display = 'none';
			connectSta.style.display = '';
		});
		confirmSta.addEventListener('click', () => {
			confirmSta.disabled = true;
			startLoading('sta', _('Menyambung sebagai client ke ') + staSsid.value + _('... menunggu terhubung dan dapat IP'));
			callSetSta(staSsid.value, staEnc.value, staKey.value,
				(staIface.value || 'wwan').trim(),
				parseInt(staChannel.value, 10) || 0).then((r) => {
				if (r && r.error)
					stopLoading(r.error, true);
			}).catch((e) => ui.addNotification(null, E('p', String(e)), 'error'))
			.finally(() => { confirmSta.disabled = false; });
		});

		const backAp = E('button', { 'class': 'btn dz-btn orange' },
			_('Kembali ke mode AP'));
		backAp.addEventListener('click', () => {
			startLoading('ap', _('Kembali ke mode AP... menunggu SSID muncul'));
			callSetMode('ap').catch((e) => stopLoading(String(e), true));
		});

		const scanBtn = E('button', { 'class': 'btn dz-btn' },
			_('Pindai jaringan sekitar'));
		scanBtn.addEventListener('click', () => {
			scanBtn.disabled = true;
			scanBtn.textContent = _('Memindai...');
			callScan().then((r) => {
				const nets = (r && r.networks) || [];
				const counts = { 1: 0, 6: 0, 11: 0 };
				nets.forEach((n) => {
					const ch = parseInt(n.channel, 10);
					[ 1, 6, 11 ].forEach((c) => {
						if (Math.abs(ch - c) < 5) counts[c]++;
					});
				});
				const best = [ 1, 6, 11 ].sort((a, b) => counts[a] - counts[b])[0];
				Array.from(apChannel.options).forEach((o) => {
					o.textContent = o.value +
						(parseInt(o.value, 10) === best ? ' ' + _('(paling sepi)') : '');
				});
				ui.addNotification(null, E('p',
					_('Rekomendasi channel AP: ') + best +
					_(' (paling sepi dari hasil pindai).')), 'info');
				scanBody.replaceChildren.apply(scanBody,
					nets.length ? nets.map((n) => {
						const pick = E('button', { 'class': 'btn dz-btn' },
							_('Pilih'));
						pick.addEventListener('click', () => {
							staSsid.value = n.ssid || '';
							staEnc.value = n.encryption || 'none';
							staChannel.value = n.channel || '';
							staKey.focus();
						});
						return E('tr', { 'class': 'tr' }, [
							E('td', { 'class': 'td' }, n.ssid || '-'),
							E('td', { 'class': 'td' }, n.channel || '-'),
							E('td', { 'class': 'td' },
								n.signal ? n.signal + ' dBm' : '-'),
							E('td', { 'class': 'td' },
								encLabel(n.encryption)),
							E('td', { 'class': 'td' }, pick)
						]);
					}) : [ E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td', 'colspan': '5' },
							_('Tidak ada jaringan ditemukan'))
					]) ]);
			}).catch((e) => ui.addNotification(null, E('p', String(e)), 'error'))
			.finally(() => {
				scanBtn.disabled = false;
				scanBtn.textContent = _('Pindai jaringan sekitar');
			});
		});

		update(status);
		poll.add(() => callStatus().then(update).catch(() => {}));

		const table = (heads, body) => E('table', { 'class': 'table' }, [
			E('tr', { 'class': 'tr table-titles' },
				heads.map((h) => E('th', { 'class': 'th' }, h))),
			body
		]);

		const card = (title, children) => E('div', { 'class': 'dz-card' },
			[ E('h3', {}, title) ].concat(children));

		return E('div', { 'class': 'dz-wrap' }, [
			E('style', {}, DZ_CSS),
			E('div', { 'class': 'dz-hero' }, [
				E('h2', {}, _('WiFi DzaWrt')),
				E('p', {}, _('WiFi internal HG680P. Satu radio, satu mode aktif: AP atau client.'))
			]),
			loadingBox,
			card(_('Status'), [
				E('table', { 'class': 'table' }, [ statusHead, statusBody ]),
				E('div', { 'class': 'cbi-page-actions' }, toggleBtn)
			]),
			card(_('Client terhubung ke AP'), [
				table([ _('Hostname'), _('IP'), _('MAC'), _('Sinyal'), _('Aksi') ], clientBody),
				E('h4', {}, _('Client diblokir')),
				table([ _('MAC'), _('Aksi') ], blockedBody)
			]),
			card(_('Pengaturan AP'), [
				field(_('SSID'), apSsid),
				field(_('Channel'), apChannel),
				field(_('Lebar channel'), apHtmode),
				field(_('Enkripsi'), apEnc),
				field(_('Password'), passwordField(apKey)),
				field(_('Tx Power'), apTxpower),
				field(_('Max client'), apMaxSta),
				field(_('AP Isolate (client tidak saling lihat)'), apIsolate),
				field(_('Sembunyi SSID'), apHidden),
				field(_('Negara'), apCountry),
				field(_('Jadwal WiFi aktif'), schedEnabled),
				field(_('WiFi mati jam'), schedOff),
				field(_('WiFi nyala jam'), schedOn),
				E('div', { 'class': 'cbi-page-actions' }, applyAp)
			]),
			card(_('Mode client (sambung ke WiFi lain)'), [
				E('div', { 'class': 'cbi-map-descr' },
					_('STB menyambung ke router/AP lain sebagai client jalur sendiri bypass netifd seperti AP (wpa_supplicant + udhcpc + NAT sendiri) dan membagikan koneksi ke LAN. Nama interface tetap manual, hanya buat data tampilan di Interfaces, tidak menggerakkan radio. Status AKTIF mode client dan IP wlan0 tampil di kartu Status (kolom IP client mode); halaman Interfaces tidak menampilkan IP interface data ini karena tidak dijalankan netifd, IP-nya tersimpan di data interface. Bila gagal tersambung dalam 60 detik, STB otomatis kembali ke mode AP agar LuCI tetap bisa diakses.')),
				E('div', { 'class': 'cbi-page-actions' }, scanBtn),
				table([ _('SSID'), _('Channel'), _('Sinyal'), _('Enkripsi'), '' ],
					scanBody),
				field(_('SSID tujuan'), staSsid),
				field(_('Enkripsi'), staEnc),
				field(_('Password'), passwordField(staKey)),
				field(_('Nama interface (data)'), staIface),
				field(_('Channel tujuan'), staChannel),
				confirmBox,
				E('div', { 'class': 'cbi-page-actions' },
					[ connectSta, ' ', confirmSta, ' ', cancelSta, ' ', backAp ])
			])
		]);
	}
});
