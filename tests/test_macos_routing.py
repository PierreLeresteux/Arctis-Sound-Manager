# Copyright (C) 2026 loteran
# SPDX-License-Identifier: GPL-3.0-or-later

"""macOS: the Mac's default output follows the headset, and generic mode
plays the software equaliser on a device the user names."""

from __future__ import annotations

import json
import threading
from unittest.mock import MagicMock, patch

import pytest

pytest.importorskip("numpy")

from arctis_sound_manager import coreaudio, device_state, macos_routing  # noqa: E402
from arctis_sound_manager.coreaudio import AudioDevice  # noqa: E402

SPEAKERS = AudioDevice(1, "MacBook Pro Speakers", "BuiltInSpeakerDevice", 2)
BLACKHOLE = AudioDevice(2, "BlackHole 2ch", "BlackHole2ch_UID", 2)
HEADSET = AudioDevice(3, "Arctis 9 Game", "arctis-game", 2)
CHAT = AudioDevice(4, "Arctis 9 Chat", "arctis-chat", 2)
TEAMS = AudioDevice(5, "Microsoft Teams Audio", "MSLoopbackDriverDevice_UID", 2)
DAC = AudioDevice(6, "Schiit Modi", "schiit-uid", 2)
MIC = AudioDevice(7, "MacBook Pro Microphone", "BuiltInMicrophoneDevice", 1)
HEADSET_MIC = AudioDevice(8, "Arctis 9 Chat", "arctis-chat-in", 1)
VIRTUAL = int.from_bytes(b'virt', 'big')
USB = int.from_bytes(b'usb ', 'big')


class FakeCoreAudio:
    def __init__(self, outputs=(TEAMS, SPEAKERS, BLACKHOLE, CHAT, HEADSET, DAC), default=SPEAKERS):
        self.outputs = list(outputs)
        self.inputs = [MIC, BLACKHOLE]
        self.default = default.id
        self.kinds = {SPEAKERS.id: coreaudio.TRANSPORT_BUILT_IN, TEAMS.id: VIRTUAL,
                      BLACKHOLE.id: VIRTUAL}

    def devices(self, side):
        return list(self.outputs if side == 'output' else self.inputs)

    def default_device(self, side):
        return self.default

    def set_default_device(self, side, device_id):
        self.default = device_id

    def transport_type(self, device_id):
        return self.kinds.get(device_id, USB)


# ── the pickers ─────────────────────────────────────────────────────────────

def test_pickers_list_devices_by_uid_without_the_blackholes():
    ca = FakeCoreAudio()
    listed = macos_routing.choices('output', ca=ca)
    assert [d['id'] for d in listed] == ['MSLoopbackDriverDevice_UID', 'BuiltInSpeakerDevice',
                                         'arctis-chat', 'arctis-game', 'schiit-uid']
    assert listed[1] == {'id': 'BuiltInSpeakerDevice', 'name': 'MacBook Pro Speakers',
                         'description': 'MacBook Pro Speakers'}
    assert [d['id'] for d in macos_routing.choices('input', ca=ca)] == ['BuiltInMicrophoneDevice']


def test_a_saved_uid_resolves_to_the_plugged_in_device():
    ca = FakeCoreAudio()
    assert macos_routing.resolve('schiit-uid', ca=ca) == 'Schiit Modi'
    assert macos_routing.resolve('Schiit Modi', ca=ca) == 'Schiit Modi'
    assert macos_routing.resolve('gone-uid', ca=ca) is None
    assert macos_routing.resolve('BlackHole2ch_UID', ca=ca) is None


# ── headset online ──────────────────────────────────────────────────────────

def test_online_moves_the_mac_to_the_headset_game_side_first():
    ca = FakeCoreAudio()
    assert macos_routing.take_default('', '', ca=ca) == 'Arctis 9 Game'
    assert ca.default == HEADSET.id


def test_online_goes_through_the_equaliser_while_it_runs():
    ca = FakeCoreAudio()
    assert macos_routing.take_default('BlackHole 2ch', '', ca=ca) == 'BlackHole 2ch'
    assert ca.default == BLACKHOLE.id


def test_online_uses_the_device_the_user_named():
    ca = FakeCoreAudio()
    macos_routing.take_default('', 'schiit-uid', ca=ca)
    assert ca.default == DAC.id


def test_online_changes_nothing_already_there_or_without_a_headset():
    ca = FakeCoreAudio(default=HEADSET)
    assert macos_routing.take_default('', '', ca=ca) is None
    ca = FakeCoreAudio(outputs=(SPEAKERS, DAC))
    assert macos_routing.take_default('', '', ca=ca) is None
    assert ca.default == SPEAKERS.id


# ── headset offline ─────────────────────────────────────────────────────────

@pytest.mark.parametrize('current', [HEADSET, CHAT, BLACKHOLE])
def test_offline_moves_the_mac_off_the_headset_to_the_chosen_device(current):
    ca = FakeCoreAudio(default=current)
    assert macos_routing.leave_default('schiit-uid', ca=ca) == 'Schiit Modi'
    assert ca.default == DAC.id


def test_offline_falls_back_to_the_built_in_speakers_not_a_virtual_device():
    ca = FakeCoreAudio(default=HEADSET)
    assert macos_routing.leave_default('', ca=ca) == 'MacBook Pro Speakers'
    ca = FakeCoreAudio(default=HEADSET)
    assert macos_routing.leave_default('unplugged-uid', ca=ca) == 'MacBook Pro Speakers'


def test_offline_without_built_in_takes_a_real_device():
    ca = FakeCoreAudio(outputs=(TEAMS, HEADSET, DAC), default=HEADSET)
    assert macos_routing.leave_default('', ca=ca) == 'Schiit Modi'


def test_offline_leaves_an_output_the_user_already_moved():
    ca = FakeCoreAudio(default=DAC)
    assert macos_routing.leave_default('BuiltInSpeakerDevice', ca=ca) is None
    assert ca.default == DAC.id


def test_offline_never_picks_the_headset_itself():
    ca = FakeCoreAudio(default=HEADSET)
    macos_routing.leave_default('arctis-chat', ca=ca)
    assert ca.default == SPEAKERS.id


def test_generic_modes_device_counts_as_the_headset():
    ca = FakeCoreAudio(default=DAC)
    assert macos_routing.leave_default('', also=('Schiit Modi',), ca=ca) == 'MacBook Pro Speakers'


def test_a_new_pick_moves_the_output_from_where_asm_put_it():
    # The headset is away and its sound already on the speakers: picking the
    # DAC now moves it there, not only at the next disconnect.
    ca = FakeCoreAudio(default=SPEAKERS)
    assert macos_routing.leave_default('schiit-uid', previous='MacBook Pro Speakers',
                                       ca=ca) == 'Schiit Modi'
    assert ca.default == DAC.id


def test_already_on_the_pick_changes_nothing():
    ca = FakeCoreAudio(default=DAC)
    assert macos_routing.leave_default('schiit-uid', previous='Schiit Modi', ca=ca) is None


# ── the core ────────────────────────────────────────────────────────────────

def _engine(**settings):
    from arctis_sound_manager.core import CoreEngine

    engine = CoreEngine.__new__(CoreEngine)
    engine.logger = MagicMock()
    engine.general_settings = MagicMock(**{
        'redirect_audio_on_connect': True, 'redirect_audio_on_disconnect': True,
        'redirect_audio_on_disconnect_device': 'schiit-uid', 'generic_device_mode': False,
        **settings})
    engine.is_device_online = lambda: True
    engine.pa_audio_manager = MagicMock()
    return engine


@pytest.fixture
def macos(monkeypatch, tmp_path):
    from arctis_sound_manager import core, soft_eq
    monkeypatch.setattr(core, 'IS_MACOS', True)
    monkeypatch.setattr(core, 'AUDIO_SUPPORTED', False)
    monkeypatch.setattr(soft_eq, 'CONFIG_FILE', tmp_path / 'soft_eq.json')
    ca = FakeCoreAudio()
    monkeypatch.setattr(macos_routing, 'coreaudio', ca)
    for fn in ('devices', 'default_device', 'set_default_device', 'transport_type'):
        monkeypatch.setattr(coreaudio, fn, getattr(ca, fn))
    device_state.clear()
    yield ca
    device_state.clear()


def test_connect_on_macos_moves_the_mac_output_not_pipewire(macos):
    engine = _engine()
    engine.redirect_to_media_sink()
    assert macos.default == HEADSET.id
    engine.pa_audio_manager.redirect_audio.assert_not_called()


def test_connect_follows_the_running_equaliser(macos):
    engine = _engine()
    engine.soft_eq = MagicMock()
    engine.soft_eq.output.status = {'running': True, 'loopback': 'BlackHole 2ch'}
    engine.redirect_to_media_sink()
    assert macos.default == BLACKHOLE.id


def test_connect_uses_play_on(macos):
    from arctis_sound_manager import soft_eq
    soft_eq.CONFIG_FILE.write_text(json.dumps({'output_device': 'Schiit Modi'}))
    _engine().redirect_to_media_sink()
    assert macos.default == DAC.id


def test_connect_respects_the_setting(macos):
    _engine(redirect_audio_on_connect=False).redirect_to_media_sink()
    assert macos.default == SPEAKERS.id


def test_disconnect_on_macos_moves_to_the_chosen_device(macos):
    macos.default = HEADSET.id
    engine = _engine()
    engine.redirect_audio_on_disconnect()
    assert macos.default == DAC.id
    engine.pa_audio_manager.redirect_audio.assert_not_called()


def test_a_new_pick_while_away_moves_the_mac_from_the_last_one(macos):
    # dbus_service runs follow_disconnect_target when the pick changes.
    macos.default = HEADSET.id
    engine = _engine(redirect_audio_on_disconnect_device='BuiltInSpeakerDevice')
    engine.device_config = None
    engine.redirect_audio_on_disconnect()
    assert macos.default == SPEAKERS.id
    engine.is_device_online = lambda: False
    engine.general_settings.redirect_audio_on_disconnect_device = 'schiit-uid'
    engine.follow_disconnect_target()
    assert macos.default == DAC.id
    engine.pa_audio_manager.redirect_audio.assert_not_called()


def test_disconnect_respects_the_setting(macos):
    macos.default = HEADSET.id
    _engine(redirect_audio_on_disconnect=False).redirect_audio_on_disconnect()
    assert macos.default == HEADSET.id


# ── the automatic mic switch ────────────────────────────────────────────────

def test_the_mac_input_moves_to_the_alternate_and_back_to_the_headset():
    ca = FakeCoreAudio()
    ca.inputs = [MIC, BLACKHOLE, HEADSET_MIC]
    ca.default_input = HEADSET_MIC.id
    ca.default_device = lambda side: ca.default if side == 'output' else ca.default_input
    ca.set_default_device = lambda side, i: setattr(ca, 'default_input', i)
    assert macos_routing.take_input('BuiltInMicrophoneDevice', ca=ca) == 'MacBook Pro Microphone'
    assert ca.default_input == MIC.id
    assert macos_routing.take_input('', ca=ca) == 'Arctis 9 Chat'
    assert macos_routing.take_input('', ca=ca) is None            # already there
    assert macos_routing.take_input('gone-uid', ca=ca) is None
    assert ca.default_input == HEADSET_MIC.id


def _mic_engine(source='__auto__', mode=3):
    from arctis_sound_manager.core import CoreEngine
    engine = CoreEngine.__new__(CoreEngine)
    engine.logger = MagicMock()
    engine.general_settings = MagicMock(micro_autoswitch=mode, micro_alt_source='BuiltInMicrophoneDevice',
                                        micro_input_source=source)
    engine.device_config = None
    engine.device_status = None
    engine.is_device_online = lambda: False
    return engine


def test_mute_on_macos_moves_the_mac_input_without_the_equaliser(macos, monkeypatch):
    from arctis_sound_manager import core
    moved = []
    monkeypatch.setattr(macos_routing, 'take_input', lambda w, fallback='': moved.append(w))
    monkeypatch.setattr(core, 'resolve_mic_autoswitch_target', lambda *a: 'BuiltInMicrophoneDevice')
    engine = _mic_engine()
    engine._auto_switch_mic('mic_status')
    assert moved == ['BuiltInMicrophoneDevice']
    assert engine.general_settings.micro_input_source == 'BuiltInMicrophoneDevice'
    monkeypatch.setattr(core, 'resolve_mic_autoswitch_target', lambda *a: '__auto__')
    engine._auto_switch_mic('mic_status')
    assert moved == ['BuiltInMicrophoneDevice', '']               # the headset's mic again


def test_with_the_equaliser_on_the_mic_its_route_swaps_the_mic_it_reads(macos, monkeypatch):
    from arctis_sound_manager import core, soft_eq
    soft_eq.CONFIG_FILE.write_text(json.dumps({'mic_enabled': True}))
    monkeypatch.setattr(macos_routing, 'take_input', lambda *a, **k: pytest.fail('input moved'))
    monkeypatch.setattr(core, 'resolve_mic_autoswitch_target', lambda *a: 'BuiltInMicrophoneDevice')
    engine = _mic_engine()
    engine.soft_eq = MagicMock()
    engine._auto_switch_mic('mic_status')
    assert engine.mic_autoswitch_source() == 'BuiltInMicrophoneDevice'
    route = soft_eq.SoftEqEngine(ca=macos, mic_override=engine.mic_autoswitch_source).mic
    macos.inputs = [MIC, BLACKHOLE, HEADSET_MIC]
    found, _ = route.physical(soft_eq.load_config(), {'input': macos.inputs})
    assert found == MIC


def test_no_alternate_once_the_switch_is_off():
    engine = _mic_engine(source='BuiltInMicrophoneDevice', mode=0)
    assert engine.mic_autoswitch_source() == ''
    assert _mic_engine(source='__auto__').mic_autoswitch_source() == ''


# ── left and right output volume (#403) ─────────────────────────────────────

@pytest.mark.parametrize('factors, value', [
    ((1.0, 1.0), 0.5), ((0.6, 0.6), 0.5), ((1.0, 0.5), 0.25), ((0.5, 1.0), 0.75),
    ((1.0, 0.0), 0.0), ((0.0, 1.0), 1.0), ((0.0, 0.0), 0.5), ((0.8, 0.4), 0.25),
])
def test_the_levels_as_one_balance(factors, value):
    from arctis_sound_manager.output_balance import balance_value
    assert balance_value(factors) == pytest.approx(value)


class BalanceCoreAudio(FakeCoreAudio):
    def __init__(self, supported=True, **kw):
        super().__init__(**kw)
        self.balances = {d.id: 0.5 for d in self.outputs} if supported else {}

    def balance(self, device_id):
        return self.balances.get(device_id)

    def set_balance(self, device_id, value):
        self.balances[device_id] = value


def test_the_headset_balance_is_set_and_given_back_even():
    ca, touched = BalanceCoreAudio(), set()
    assert macos_routing.set_headset_balance(0.25, touched=touched, ca=ca) == 'Arctis 9 Game'
    assert ca.balances[HEADSET.id] == 0.25 and touched == {'arctis-game'}
    assert macos_routing.set_headset_balance(0.25, touched=touched, ca=ca) is None
    assert macos_routing.set_headset_balance(0.5, touched=touched, ca=ca) == 'Arctis 9 Game'
    assert ca.balances[HEADSET.id] == 0.5 and touched == set()


def test_a_balance_set_in_system_settings_is_left_while_the_option_is_off():
    ca = BalanceCoreAudio()
    ca.balances[HEADSET.id] = 0.3
    assert macos_routing.set_headset_balance(0.5, touched=set(), ca=ca) is None
    assert ca.balances[HEADSET.id] == 0.3


def test_generic_modes_device_takes_the_balance():
    ca = BalanceCoreAudio()
    macos_routing.set_headset_balance(0.75, wanted='schiit-uid', touched=set(), ca=ca)
    assert ca.balances[DAC.id] == 0.75 and ca.balances[HEADSET.id] == 0.5


def test_a_device_without_a_balance_control_says_so():
    with pytest.raises(LookupError):
        macos_routing.set_headset_balance(0.25, touched=set(), ca=BalanceCoreAudio(supported=False))


def _balance_engine(left, right, playing):
    engine = _engine(output_balance_enabled=True, output_volume_left=left,
                     output_volume_right=right)
    engine.soft_eq = MagicMock()
    engine.soft_eq.output.status = {'running': playing}
    return engine


@pytest.fixture
def balance_mac(macos, monkeypatch):
    ca = BalanceCoreAudio()
    for fn in ('devices', 'balance', 'set_balance'):
        monkeypatch.setattr(coreaudio, fn, getattr(ca, fn))
    return ca


def test_without_the_equaliser_the_headset_balance_carries_the_levels(balance_mac):
    engine = _balance_engine(100, 50, playing=False)
    assert engine.apply_output_balance() is True
    assert balance_mac.balances[HEADSET.id] == pytest.approx(0.25)
    engine.soft_eq.refresh_balance.assert_called_once()


def test_while_the_equaliser_plays_the_headset_stays_even(balance_mac):
    engine = _balance_engine(100, 50, playing=False)
    engine.apply_output_balance()
    engine.soft_eq.output.status = {'running': True}     # the equaliser scales each ear
    assert engine.apply_output_balance() is True
    assert balance_mac.balances[HEADSET.id] == 0.5


def test_no_balance_control_is_logged_once(macos, monkeypatch):
    ca = BalanceCoreAudio(supported=False)
    for fn in ('devices', 'balance', 'set_balance'):
        monkeypatch.setattr(coreaudio, fn, getattr(ca, fn))
    engine = _balance_engine(100, 50, playing=False)
    assert engine.apply_output_balance() is False
    engine.apply_output_balance()
    assert engine.logger.info.call_count == 1


# ── generic mode ────────────────────────────────────────────────────────────

def _generic_engine(output='schiit-uid', source=''):
    from arctis_sound_manager.config import load_device_configurations
    from arctis_sound_manager.core import CoreEngine

    engine = CoreEngine.__new__(CoreEngine)
    engine.logger = MagicMock()
    engine._logged_no_device = False
    engine._device_ready = False
    engine.device_config = None
    engine.usb_device = None
    engine.device_status = None
    engine.oled_manager = None
    engine.general_settings = MagicMock(generic_device_mode=True, generic_output_device=output,
                                        generic_input_device=source)
    engine.device_configurations = load_device_configurations()
    engine.setup_loopbacks = MagicMock()
    engine._claim_default_source = MagicMock()
    engine.redirect_to_media_sink = MagicMock()
    engine.teardown = MagicMock()
    return engine


def test_generic_mode_on_macos_takes_the_named_device_without_pipewire(macos):
    engine = _generic_engine(source='BuiltInMicrophoneDevice')
    with patch('arctis_sound_manager.sonar_to_pipewire.check_and_fix_stale_configs') as repair:
        assert engine._setup_generic_device() is True
    assert device_state.get_physical_out_game() == 'Schiit Modi'
    assert device_state.get_physical_in() == 'MacBook Pro Microphone'
    assert engine._device_ready is True
    assert engine.is_device_online() is True
    engine.redirect_to_media_sink.assert_called_once()
    repair.assert_not_called()
    engine.setup_loopbacks.assert_not_called()
    engine._claim_default_source.assert_not_called()


def test_generic_mode_waits_for_a_device_that_is_not_plugged_in(macos):
    engine = _generic_engine(output='gone-uid')
    assert engine._setup_generic_device() is True
    assert engine._device_ready is False
    assert device_state.get_physical_out_game() == ''


def test_the_equaliser_plays_on_generic_modes_device():
    from arctis_sound_manager import soft_eq

    engine = soft_eq.SoftEqEngine(ca=FakeCoreAudio(), fallback_output=lambda: 'Schiit Modi',
                                  fallback_mic=lambda: 'MacBook Pro Microphone')
    devices = {'output': engine._ca.devices('output'), 'input': engine._ca.devices('input')}
    config = soft_eq.load_config() | {'output_device': '', 'mic_input_device': ''}
    assert engine.output.physical(config, devices)[0] == DAC
    assert engine.mic.physical(config, devices)[0] == MIC
    # "Play on" still wins.
    config['output_device'] = 'arctis-game'
    assert engine.output.physical(config, devices)[0] == HEADSET


def test_settings_list_coreaudio_devices_on_macos(monkeypatch):
    from arctis_sound_manager import dbus_service
    from arctis_sound_manager.dbus_service import ArctisManagerDbusSettingsService

    monkeypatch.setattr(dbus_service, 'IS_MACOS', True)
    monkeypatch.setattr(macos_routing, 'choices',
                        lambda side: [{'id': side, 'name': side, 'description': side}])
    get = ArctisManagerDbusSettingsService.get_list_options.__dict__["__DBUS_METHOD"].fn
    service = MagicMock()
    for name, side in (('pulse_audio_devices', 'output'), ('external_audio_devices', 'output'),
                       ('pulse_audio_sources', 'input')):
        assert json.loads(get(service, name))[0]['id'] == side
    service.core_engine.pa_audio_manager.sink_list_wrapper.assert_not_called()


def test_turning_generic_mode_off_on_macos_drops_its_device(macos):
    engine = _generic_engine()
    engine._setup_generic_device()
    assert engine.device_config.generic
    engine.general_settings.generic_device_mode = False
    engine.general_settings.preferred_device = None
    engine._detect_lock = threading.Lock()
    engine._device_configured_event = threading.Event()
    engine._find_hid_device = MagicMock(return_value=None)
    engine._libusb_list_is_stale = MagicMock(return_value=False)
    engine.configure_virtual_sinks()
    engine.teardown.assert_called_once()
