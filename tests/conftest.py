# Copyright (C) 2026 loteran
# SPDX-License-Identifier: GPL-3.0-or-later

"""Suite-wide test safety nets."""

import os
import shlex
import subprocess
from pathlib import Path

import pytest

# Everything that can reach into the live audio graph. Read-only calls are
# included deliberately: a unit test that shells out to the running server is
# reading the developer's machine rather than its own fixture, which is how
# tests come to pass or fail for reasons that have nothing to do with the code.
#
# The service managers are here for the worst case of the lot. Restarting
# pipewire/wireplumber re-enumerates every ALSA device: each physical sink and
# source is destroyed and rebuilt under a new node id, every stream on them is
# interrupted, and the user is left with their sound in pieces — from a test
# run that reported nothing but passes.
_AUDIO_TOOLS = frozenset({
    "pactl", "pacmd", "pasuspender", "wpctl", "pw-cli", "pw-metadata",
    "pw-link", "pw-loopback", "pw-cat", "pw-play", "pw-record", "pw-dump",
    "amixer", "alsactl",
    "systemctl", "dinitctl", "service", "pipewire", "pipewire-pulse",
    "wireplumber", "pulseaudio", "pkill", "killall",
})


def _audio_tool(args, shell: bool) -> str | None:
    """The audio or service binary *args* would run, if any.

    Every token is checked, not just the first: the real calls are wrapped
    (``setsid systemctl …``, ``sh -c "sleep 2 && systemctl --user restart …"``)
    and looking only at argv[0] would wave both of those straight through.
    """
    if isinstance(args, (str, bytes, os.PathLike)):
        args = [args]
    tokens: list[str] = []
    for arg in args:
        text = os.fsdecode(arg) if isinstance(arg, (bytes, os.PathLike)) else str(arg)
        if shell or " " in text:
            try:
                tokens.extend(shlex.split(text))
            except ValueError:
                tokens.extend(text.split())
        else:
            tokens.append(text)
    for token in tokens:
        name = os.path.basename(token)
        if name in _AUDIO_TOOLS:
            return name
    return None


# Tests that only hold on Linux, skipped on macOS (see docs/macos.md). They
# drive the libusb/hidraw path that macOS replaces with hidapi, need pulsectl
# (Linux only), /proc or an init system ASM can drive (systemd, dinit), run the
# shell scripts under bash 4 features macOS's bash 3.2 lacks, or open unix sockets under paths longer than macOS allows.
# Marking a test @pytest.mark.linux_only does the same.
_LINUX_ONLY = frozenset({
    "test_audio_only_device.py::test_kernel_detach_is_a_no_op",
    "test_clip_audio_sources.py::test_a_pulse_failure_does_not_invent_sonar_monitors",
    "test_clip_audio_sources.py::test_a_sink_outside_sonar_is_recorded_under_the_app_name",
    "test_clip_audio_sources.py::test_idle_sonar_channels_still_get_a_track",
    "test_clip_audio_sources.py::test_missing_sonar_channels_are_not_invented",
    "test_clip_audio_sources.py::test_no_sonar_never_asks_for_monitors_that_do_not_exist",
    "test_clip_audio_sources.py::test_no_sonar_records_the_system_output_once",
    "test_clip_audio_sources.py::test_the_mic_is_its_own_track",
    "test_clip_audio_sources.py::test_track_names_survive_an_application_name_with_punctuation",
    "test_clip_audio_sources.py::test_two_sinks_running_the_same_app_do_not_collide",
    "test_clip_feedback_and_game.py::test_a_blocked_app_on_the_game_channel_is_still_blocked",
    "test_clip_feedback_and_game.py::test_a_browser_alone_is_still_not_a_game",
    "test_clip_feedback_and_game.py::test_a_game_is_not_blocked_for_a_word_inside_a_longer_one",
    "test_clip_feedback_and_game.py::test_a_video_player_on_the_game_channel_does_not_arm_the_capture",
    "test_clip_feedback_and_game.py::test_an_unlisted_app_is_still_taken_as_the_game",
    "test_clip_feedback_and_game.py::test_corked_and_sinkless_streams_do_not_count",
    "test_clip_feedback_and_game.py::test_display_names_of_blocked_apps_are_blocked",
    "test_clip_feedback_and_game.py::test_nothing_playing_is_not_a_guess",
    "test_clip_feedback_and_game.py::test_order_does_not_decide_it",
    "test_clip_feedback_and_game.py::test_strict_does_not_guess_from_an_unknown_app",
    "test_clip_feedback_and_game.py::test_the_eq_input_counts_as_the_game_channel",
    "test_clip_feedback_and_game.py::test_the_steam_client_is_not_a_game",
    "test_clip_feedback_and_game.py::test_the_stream_on_the_game_channel_wins",
    "test_clips_opt_in.py::test_cancelling_the_uninstall_changes_nothing",
    "test_clips_opt_in.py::test_the_main_window_builds_with_clips_off",
    "test_dbus_name_taken.py::test_owner_is_named_by_pid_and_command_line",
    "test_device_detection.py::test_kernel_detach_covers_all_interfaces",
    "test_ducking.py::test_engine_stays_idle_when_disabled",
    "test_filter_chain_idle_queries.py::test_crash_loop_still_arms_safe_mode_when_a_node_is_missing",
    "test_filter_chain_idle_queries.py::test_missing_node_consults_is_active_and_nrestarts",
    "test_filter_chain_idle_queries.py::test_no_graph_still_queries",
    "test_game_preset_runner.py::test_router_starts_the_runner",
    "test_game_presets.py::test_client_fallback_finds_silent_game",
    "test_game_presets.py::test_client_fallback_ignores_plain_apps",
    "test_game_presets.py::test_client_fallback_launcher_env_without_runtime_hint",
    "test_game_presets.py::test_game_stream_without_pid_takes_it_from_its_client",
    "test_hidraw_transport.py::test_hidraw_choice_opens_the_nodes_and_detaches_nothing",
    "test_hidraw_transport.py::test_hidraw_falls_back_to_libusb_without_a_command_node",
    "test_hidraw_transport.py::test_rules_without_hidraw_skip_the_attempt",
    "test_kernel_driver_diagnostics.py::TestBehaviourUnchanged::test_eacces_still_sets_permission_error_and_returns_false",
    "test_oled_renderer.py::test_load_font_falls_back_on_old_pillow",
    "test_oracle_bench.py::test_systemctl_shim_verbs",
    "test_oracle_dbus.py::test_fresh_processes_sees_a_just_started_child",
    "test_oracle_versions_init.py::test_dinitctl_real_name_of_filter_chain",
    "test_oracle_versions_init.py::test_dinitctl_start_status_stop",
    "test_oracle_versions_init.py::test_pid1_comm_follows_the_symlink_name",
    "test_oracle_versions_init.py::test_rc_service_verbs_and_exit_codes",
    "test_output_balance.py::test_a_slider_change_keeps_the_main_volume",
    "test_output_balance.py::test_apply_only_touches_named_unbalanced_sinks",
    "test_output_balance.py::test_set_main_volume_keeps_the_balance",
    "test_output_balance.py::test_turning_it_off_evens_the_sides_at_the_louder_level",
    "test_output_profiles.py::test_router_starts_the_runner",
    "test_pipeable_scripts.py::test_uninstaller_survives_being_piped_into_bash",
    "test_preferred_device.py::test_configure_virtual_sinks_falls_back_and_logs_when_preferred_is_absent",
    "test_preferred_device.py::test_configure_virtual_sinks_prefers_the_configured_device_regardless_of_order",
    "test_preferred_device.py::test_configure_virtual_sinks_tolerates_missing_general_settings",
    "test_preferred_device.py::test_configure_virtual_sinks_unchanged_when_no_preference",
    "test_pro_wireless_audio_pid_365.py::test_hid_interfaces_are_still_detached_and_claimed",
    "test_redirect_target.py::test_quit_never_restores_a_stale_default_when_the_redirect_is_on",
    "test_redirect_target.py::test_quit_restores_the_previous_default_with_the_redirect_off",
    "test_redirect_target.py::test_router_keeps_following_the_default_with_the_redirect_off",
    "test_redirect_target.py::test_router_moves_headset_off_streams_to_the_redirect_target_not_the_default",
    "test_redirect_target.py::test_router_redirects_even_when_the_default_is_an_arctis_channel",
    "test_remote_control.py::test_list_streams_one_entry_per_app_and_skips_asm_own_streams",
    "test_remote_control.py::test_route_moves_every_stream_of_the_app_and_saves_it",
    "test_remote_control.py::test_route_rejects_unknown_channel",
    "test_remote_control.py::test_route_saves_even_when_the_app_is_not_playing",
    "test_remote_control.py::test_route_uses_the_composite_key_for_generic_names",
    "test_restart_user_services_sh.py::test_dinit_box_restarts_the_running_daemon",
    "test_restart_user_services_sh.py::test_upgrade_asks_the_tray_to_restart_as_the_user",
    "test_runtime_staleness.py::test_no_banner_when_nothing_changed",
    "test_runtime_staleness.py::test_restart_request_reaches_a_listening_gui",
    "test_single_instance_guard.py::test_command_is_readable_after_the_sender_has_gone",
    "test_single_instance_guard.py::test_losing_the_race_hands_over_instead_of_evicting",
    "test_single_instance_guard.py::test_plain_socket_restart_request_is_heard_by_qlocalserver",
    "test_single_instance_guard.py::test_socket_left_by_a_killed_instance_is_taken_over",
    "test_single_instance_guard.py::test_starting_instance_is_found_even_though_it_never_replies",
    "test_single_instance_guard.py::test_starting_instance_keeps_its_socket",
    "test_sonar_switch_repairs_configs.py::test_spatial_toggle_moves_the_link_in_the_daemon",
    "test_sonar_to_pipewire.py::test_ensure_filter_chain_healthy_enters_safe_mode_on_high_nrestarts",
    "test_sonar_to_pipewire.py::test_ensure_filter_chain_healthy_inactive_starts_and_recovers",
    "test_sonar_to_pipewire.py::test_ensure_filter_chain_healthy_inactive_stays_down_enters_safe_mode",
    "test_sonar_to_pipewire.py::test_restart_filter_chain_crash_loop_enters_safe_mode",
    "test_sonar_to_pipewire.py::test_restart_filter_chain_stable_no_safe_mode",
    "test_uninstall_service_safety.py::test_a_confirmed_removal_does_stop_the_services",
    "test_uninstall_service_safety.py::test_no_terminal_means_nothing_is_stopped",
})


# Test modules that import pulsectl, through the media router, as they load:
# macOS has no pulsectl, so they cannot even be collected there.
collect_ignore = [] if __import__("sys").platform.startswith("linux") else [
    "test_external_output.py",
    "test_router_dbus_persistent.py",
]


# CoreEngine's methods are spread over core.py and its mixins (core_redirect,
# core_loopbacks, ...), each importing IS_MACOS / AUDIO_SUPPORTED itself: a
# test that wants one platform's paths pins them all.
_PLATFORM_MODULES = ("core", "core_redirect", "core_loopbacks")


@pytest.fixture
def pin_platform(monkeypatch):
    """pin_platform(macos=True|False): CoreEngine takes that platform's paths."""
    import importlib

    def pin(macos: bool) -> None:
        for name in _PLATFORM_MODULES:
            module = importlib.import_module(f"arctis_sound_manager.{name}")
            if hasattr(module, "IS_MACOS"):
                monkeypatch.setattr(module, "IS_MACOS", macos)
            if hasattr(module, "AUDIO_SUPPORTED"):
                monkeypatch.setattr(module, "AUDIO_SUPPORTED", not macos)
    return pin


def pytest_collection_modifyitems(config, items):
    import sys
    if sys.platform.startswith("linux"):
        return
    skip = pytest.mark.skip(reason="Linux only")
    for item in items:
        test_id = item.nodeid.split("[", 1)[0].removeprefix("tests/")
        if test_id in _LINUX_ONLY or item.get_closest_marker("linux_only"):
            item.add_marker(skip)


def pytest_configure(config):
    """Give the whole suite a throwaway HOME before any test module imports.

    Half of this package's paths are module-level constants built from
    ``Path.home()`` — ``settings.json``, ``channel_volumes.json``,
    ``eq_bands.json``, ``output_preference.json``, the filter-chain drop-ins.
    They are resolved at *import* time, so a fixture cannot move them after the
    fact; by the time one runs, the constant already points at the developer's
    real configuration. Any test that writes through one of those constants
    rewrites the live setup of whoever ran the suite, and the running daemon
    picks the change up on its own — which is how a test run ends with the
    sound genuinely broken and no failure to show for it.

    Doing it in ``pytest_configure`` is what makes it work: conftest is
    imported before test modules are collected, so every ``Path.home()``
    evaluated during collection sees the temporary directory.

    ``ASM_TEST_REAL_HOME`` keeps the original around for the rare test that
    needs to know what a real home looks like.
    """
    import tempfile

    config.addinivalue_line(
        "markers",
        "live_spawn: this test must spawn a real process to observe how it was "
        "spawned (issue #123's posix_spawn-vs-fork guards), so the live-audio "
        "Popen block is lifted for it. Only for commands that read and change "
        "nothing — 'systemctl show', '--version'. Never for anything that "
        "moves a sink, a link or a service.",
    )

    real_home = os.path.expanduser("~")
    fake_home = tempfile.mkdtemp(prefix="asm-test-home-")
    os.environ["ASM_TEST_REAL_HOME"] = real_home
    os.environ["HOME"] = fake_home
    for name, sub in (("XDG_CONFIG_HOME", ".config"),
                      ("XDG_DATA_HOME", ".local/share"),
                      ("XDG_STATE_HOME", ".local/state"),
                      ("XDG_CACHE_HOME", ".cache")):
        path = os.path.join(fake_home, *sub.split("/"))
        os.makedirs(path, exist_ok=True)
        os.environ[name] = path


@pytest.fixture(autouse=True)
def _pw_graph_mirror_off(monkeypatch):
    """The long-lived pw-dump mirror stays inert unless a test opts in."""
    monkeypatch.setenv("ASM_PW_MONITOR", "0")
    yield
    from arctis_sound_manager import pw_graph_mirror
    pw_graph_mirror._reset_for_tests()


@pytest.fixture(autouse=True)
def _no_live_audio_commands_suitewide(monkeypatch, request):
    """Refuse to run pactl/pw-* against the developer's own sound server.

    The suite runs on machines with a *live* ASM daemon, and its subjects are
    the very functions that move default sinks, destroy nodes, relink ports and
    respawn loopbacks. A test that reaches one of those for real does not fail
    — it succeeds, against the developer's audio, and leaves them with their
    sound broken and nothing in the output saying why.

    Blocking at ``Popen`` covers ``run``/``check_output``/``call`` in one
    place, since all of them go through it. Tests that mean to exercise a
    command patch ``subprocess.run`` (or the module's own reference) and never
    reach this; anything that trips it is a test talking to the real system,
    which is the bug being reported here rather than an inconvenience.
    """
    if request.node.get_closest_marker("live_spawn") is not None:
        # The spawn-path guards cannot be satisfied by a mock: what they assert
        # is which syscall CPython used to start the process, which only exists
        # if a process is really started. They are held to read-only commands
        # and skip themselves when the binary is absent.
        yield
        return

    real_popen = subprocess.Popen

    class _GuardedPopen(real_popen):
        def __init__(self, args, *rest, **kwargs):
            tool = _audio_tool(args, bool(kwargs.get("shell")))
            if tool is not None:
                raise AssertionError(
                    f"the test suite tried to run {tool!r} against the live "
                    f"audio server: {args!r}. Mock the call — running it for "
                    f"real rewrites the routing of whoever runs the tests.")
            super().__init__(args, *rest, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", _GuardedPopen)
    yield


@pytest.fixture(autouse=True)
def _no_live_pulse_connection_suitewide(monkeypatch):
    """Same rule for pulsectl: no test opens a socket to the real server.

    ``pulsectl.Pulse`` is how volumes are set and streams are moved, and a
    connection made in a test is a connection to the machine running it.
    """
    try:
        import pulsectl
    except (ImportError, OSError):
        # OSError, not just ImportError: pulsectl dlopen()s libpulse.so.0 at
        # import time and raises OSError when it is absent. On a container or
        # a headless box without PulseAudio that took the whole suite down
        # with a ctypes traceback, instead of skipping a guard that has
        # nothing left to guard. No pulsectl means no live connection to make.
        #
        # `yield` and not a bare `return`: this is a generator fixture, and
        # returning without yielding makes pytest fail the test outright with
        # "did not yield a value". The original ImportError branch had the
        # same hole; it was simply never reached in CI, where pulsectl is
        # always importable.
        yield
        return

    def _refuse(*_args, **_kwargs):
        raise AssertionError(
            "the test suite tried to open a real pulsectl connection. Patch "
            "pulsectl.Pulse — a live connection reads and writes the "
            "developer's own audio server.")

    monkeypatch.setattr(pulsectl, "Pulse", _refuse)
    yield


@pytest.fixture(autouse=True)
def _isolated_proc_root_suitewide(tmp_path_factory, monkeypatch):
    """Keep the orphan-loopback sweep away from the real ``/proc``, everywhere.

    ``LoopbackManager.start()`` sweeps ``/proc`` for orphaned ``pw-loopback``
    survivors and SIGTERMs any process whose capture-side ``node.name``
    matches the channel it is about to launch. This suite runs on developer
    machines that have a *live* ASM daemon with real ``Arctis_Game`` /
    ``Arctis_Chat`` / ``Arctis_Media`` loopbacks: a test that reaches the
    sweep against the real ``/proc`` would kill the developer's own audio
    routing mid-run.

    ``tests/test_loopback_manager.py`` has its own module-level fixture for
    this, but the danger is not confined to that file — any future test that
    ends up calling ``start()`` inherits it. Pinning ``_PROC_ROOT`` to an
    empty directory for the whole suite makes the safe behaviour the default
    rather than something each new test file has to remember.

    Tests that exercise the sweep itself override ``_PROC_ROOT`` locally,
    which still works: this fixture only sets the baseline.
    """
    try:
        from arctis_sound_manager import loopback_manager
    except Exception:  # pragma: no cover - module import is not this fixture's job
        return
    empty = tmp_path_factory.mktemp("empty_proc")
    monkeypatch.setattr(loopback_manager, "_PROC_ROOT", str(empty), raising=False)
    yield Path(empty)


@pytest.fixture(autouse=True)
def _isolated_conf_dir_suitewide(tmp_path_factory, monkeypatch):
    """Keep the suite away from the developer's real filter-chain configs.

    ``sonar_to_pipewire._CONF_DIR`` points at
    ``~/.config/pipewire/filter-chain.conf.d`` — the *live* audio configuration
    of whoever runs the suite. Any test reaching a code path that reads it
    silently inherits that machine's state (which made four
    ``ensure_physical_output_links`` tests fail the moment it learned to read
    the Output channel's configured target), and any path that *writes* it
    would rewrite a developer's working audio setup mid-run.

    Tests that need a config directory monkeypatch ``_CONF_DIR`` themselves;
    this only moves the default away from the real one.
    """
    try:
        from arctis_sound_manager import sonar_to_pipewire
    except Exception:  # pragma: no cover - module import is not this fixture's job
        return
    empty = tmp_path_factory.mktemp("empty_conf_d")
    monkeypatch.setattr(sonar_to_pipewire, "_CONF_DIR", Path(empty), raising=False)
    yield Path(empty)


@pytest.fixture(autouse=True)
def _isolated_routing_overrides_suitewide(tmp_path_factory, monkeypatch):
    """Keep the suite away from the developer's real routing overrides.

    ``pw_utils.OVERRIDES_FILE`` points at
    ``~/.config/arctis_manager/routing_overrides.json`` — the app→sink pins of
    whoever runs the suite. Any code path that consults them silently inherits
    that machine's state: a redirect_audio test broke on a dev box purely
    because the real file happened to pin Discord to the Chat channel, so the
    stream the test expected to be migrated was (correctly) left alone.

    Tests that need pins monkeypatch the path themselves; this only moves the
    default away from the real one.
    """
    try:
        from arctis_sound_manager import pw_utils
    except Exception:  # pragma: no cover - module import is not this fixture's job
        return
    empty = tmp_path_factory.mktemp("empty_overrides")
    monkeypatch.setattr(
        pw_utils, "OVERRIDES_FILE", Path(empty) / "routing_overrides.json",
        raising=False,
    )
    yield


@pytest.fixture(autouse=True)
def _fresh_shared_pulse():
    """gui.shared_pulse keeps one connection for the process (#469); a test
    that fakes pulsectl must not get the previous test's fake back."""
    import sys
    yield
    module = sys.modules.get("arctis_sound_manager.shared_pulse")
    if module is not None:
        module._pulse = module._owner = None
