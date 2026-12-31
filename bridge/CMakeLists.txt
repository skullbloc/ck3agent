cmake_minimum_required(VERSION 3.16)

# Release version: ../VERSION in a public tree (written by release/export.py,
# CalVer "2026.10.0"); the research checkout has none and keeps 0.1.0.
# CK3_BRIDGE_VERSION is the full string; project() gets its numeric prefix so
# a suffixed version ("2026.10.0rc2") still configures.
set(CK3_BRIDGE_VERSION "0.1.0")
if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/../VERSION")
    file(READ "${CMAKE_CURRENT_SOURCE_DIR}/../VERSION" _ck3_ver)
    string(STRIP "${_ck3_ver}" CK3_BRIDGE_VERSION)
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
        "${CMAKE_CURRENT_SOURCE_DIR}/../VERSION")
endif()
if(NOT CK3_BRIDGE_VERSION MATCHES "^([0-9]+(\\.[0-9]+)*)")
    message(FATAL_ERROR "VERSION '${CK3_BRIDGE_VERSION}' does not start with a number")
endif()
# On Windows CMake would settle on Debug, whose asserts end the player's game. Said before project(), which decides it.
if(CK3_PLATFORM STREQUAL "windows" AND NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE RelWithDebInfo CACHE STRING "" FORCE)
endif()
project(ck3_bridge VERSION ${CMAKE_MATCH_1} LANGUAGES CXX C)
# Global, so every target that compiles the handshake code sees it.
add_compile_definitions(CK3_BRIDGE_VERSION="${CK3_BRIDGE_VERSION}")

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

# ═════════════════════════════════════════════════════════════════════════════
# PLATFORM LAYER — BEGIN (docs/adr/0001-windows-macos-port.md, phase P2)
#
# CK3_PLATFORM picks the one bridge/src/os/<platform>/ implementation that is
# compiled (interfaces: include/os/os.h).
#
#   linux    the default and the only platform that builds the bridge. The
#            layer is a separate static library, ck3_os, that ck3_bridge does
#            NOT link yet: libck3_bridge.so is built exactly as before, from
#            the same sources with the same flags and the same four exports.
#            Routing the bridge through bridge::os is the rest of P2.
#   windows  build ONLY the platform layer (the Win32 cells in CK3_WIN_CELLS,
#   macos    typed refusals for the rest; macOS is all refusals) and its tests,
#            then stop: the rest of this file is the Linux bridge and is never
#            reached. The windows-latest and macos-14 CI legs build and run
#            them with MSVC and Apple clang; from Linux,
#            cmake/toolchains/clang-cl-xwin.cmake cross-builds the Windows
#            leg and runs its tests under wine.
#
# Tests (BUILD_BRIDGE_TESTS, declared with the other tests further down; read
# here from the cache): the portable test_os_<t> everywhere;
# test_os_linux_adapters on linux, plus both stub TUs compiled as strict C++17
# by the host compiler (test_os_stubs_windows, test_os_stubs_macos);
# test_os_stubs on windows/macos; test_os_win_<cell> on windows.
# ═════════════════════════════════════════════════════════════════════════════
# The bridge core: one source list for both builds (ADR 0001 P5). Linux links it
# into libck3_bridge.so; Windows compiles it (minus the Linux-only
# launcher_bypass.cpp) into ck3_bridge_core_win, linked into msacm32.dll.
set(CK3_BRIDGE_SOURCES
    src/bridge_init.cpp
    src/hooks.cpp
    src/ipc_server.cpp
    src/client_slot.cpp
    src/game_state.cpp
    src/observation.cpp
    src/dispatch_router.cpp
    src/json_helpers.cpp
    src/query_handlers.cpp
    src/action_handlers.cpp
    src/quit_game.cpp             # The game's own Exit to Desktop (quit_game.h)
    src/personality.cpp
    src/personality_world_reset.cpp
    # The save/world IDENTITY and the cross-process lock carrier.
    # Both ENGINE-FREE, so bridge/test/acceptance_save_identity links them
    # verbatim and proves the negative control with no CK3 running.
    src/personality_persist.cpp
    src/world_identity.cpp
    src/ai_eval_hook.cpp
    src/event_handler.cpp
    src/name_tables.cpp
    src/world_epoch.cpp
    src/runtime_resolver.cpp
    src/build_id_witness.cpp      # leg (e): the observed BuildID + strictness witness
    src/sig_scanner.cpp
    src/intent_dispatch.cpp
    src/intent_queue.cpp          # IntentQueue members, engine-free (test_intent_lookup)
    src/factions.cpp              # faction management, both seats (re_factions.md)
    src/seat_levers.cpp           # The seat's event answer table, its AI budget read
    src/army_orders.cpp           # Disband / move / hold, default OFF (army_orders.h)
    src/siege_read.cpp            # A siege's progress, need and what holds it (siege_view.h)
    src/ai_veto.cpp               # The seat's veto of the AI's posts (ai_veto.h)
    src/snapshot.cpp
    src/session.cpp
    src/actor_resolve.cpp         # The one resolver of an unnamed actor
    src/deferred_drain.cpp
    src/war_score_hook.cpp
    src/war_declaration_hook.cpp
    # The ended-war ledger: a PURE half (war_history.cpp, compiled
    # standalone by test_war_history) and the WAR_END_CORE hook + IPC handler.
    src/war_history.cpp
    src/war_history_hook.cpp
    src/scheme_init_hook.cpp
    src/scheme_engine.cpp         # the scheme reads + CanStartScheme (re_schemes.md)
    src/ai_cb_selector_hook.cpp
    src/marriage_observation_hook.cpp
    src/council_task_hook.cpp
    src/council_suppress_hook.cpp
    src/offgoal_war_veto_hook.cpp
    src/offset_validator.cpp
    src/phase3_probes.cpp
    src/launcher_bypass.cpp
    src/lobby_view_hook.cpp
    src/map_graph.cpp
    # .9 — the event pipeline: a PURE scheduler + a PURE
    # ticket/apply layer + the engine-facing conductor. The first three
    # are also compiled standalone by test_pipeline (no CK3 binary).
    src/flush_scheduler.cpp
    src/ticket_table.cpp
    src/flush_apply.cpp
    src/pipeline.cpp
    # The mode policy table. PURE; compiled standalone by
    # test_pipeline_mode. NOTE FOR HOST TARGETS: dispatch_router.cpp and
    # ipc_server.cpp both call into this TU, so any test target that compiles
    # either of them must list src/pipeline_mode.cpp too or it will not link
    # (a target added on a branch cut before the mode table merges cleanly and
    # then fails to link: a semantic collision only the build can see).
    src/pipeline_mode.cpp
    # The deferred lock's refusal count. A LEAF TU for the same
    # reason pipeline_mode.cpp is one: dispatch_router.cpp reports them, so every
    # host target that compiles dispatch_router.cpp needs this too. They are NOT
    # in deferred_drain.cpp, which needs bridge.h and the bridge log.
    src/clock_leak_backstop.cpp
    src/deferred_counters.cpp
    # The decision-budget ledger. PURE; compiled standalone
    # by test_budget_ledger.
    src/budget_ledger.cpp
    src/action_args.cpp
    # The conductor's payload store + drain correlation, keyed by
    # the BRIDGE-MINTED ticket. PURE (rapidjson only); compiled standalone by
    # test_drain_registry.
    src/drain_registry.cpp
    # The pulse ledger, the episode policy
    # and the unavailability ledger. All PURE (no engine deps) and compiled
    # standalone by their own tests.
    src/pulse_ledger.cpp
    src/episode_policy.cpp
    src/unavailability.cpp
    # The MEASURED game-days-per-wall-second of the running condition —
    # the only honest conversion between the covariate's unit and the unit every
    # question about it is asked in. PURE, host-tested by test_clock_rate.
    src/clock_rate.cpp
    # The instance naming rules — which socket to bind, which
    # telemetry dir to append to, which log to open. PURE (libc only) and
    # compiled standalone by test_instance_paths.
    src/instance_paths.cpp
    src/log_archive.cpp
    # The game-day pause alarm's state. PURE; host-tested by test_pause_alarm.
    src/pause_alarm.cpp
    # The socket lives only in the game process: close-on-exec
    # descriptors, and a non-game process closes a listener it inherited.
    # PURE (libc only); host-tested by test_listener_fd.
    src/listener_fd.cpp
)

set(CK3_PLATFORM "linux" CACHE STRING "Platform layer implementation: linux|windows|macos")
set_property(CACHE CK3_PLATFORM PROPERTY STRINGS linux windows macos)
set(CK3_TARGET "" CACHE STRING "CK3 build the library is for: empty (the pinned one) or 1_21_2")
if(NOT CK3_PLATFORM MATCHES "^(linux|windows|macos)$")
    message(FATAL_ERROR "CK3_PLATFORM='${CK3_PLATFORM}': must be linux, windows or macos")
endif()
if(CK3_PLATFORM STREQUAL "linux" AND NOT CMAKE_SYSTEM_NAME STREQUAL "Linux")
    message(FATAL_ERROR "CK3_PLATFORM=linux on a ${CMAKE_SYSTEM_NAME} host: the bridge "
        "is Linux-only. Configure with -DCK3_PLATFORM=windows or -DCK3_PLATFORM=macos "
        "to build the platform-layer stubs.")
endif()
message(STATUS "ck3 platform layer: ${CK3_PLATFORM}")

if(MSVC)
    set(CK3_OS_WARNINGS /W4 /permissive-)
    # The tests use the standard C library (getenv, fopen) on purpose.
    add_compile_definitions(_CRT_SECURE_NO_WARNINGS)
else()
    set(CK3_OS_WARNINGS -Wall -Wextra)
endif()

# THE MSVC STAND-IN. The public windows-latest leg compiles with cl.exe; the
# test host cross-builds with clang-cl, which accepts GNU extensions cl.exe rejects,
# so a source can build there and fail on the public leg (cl.exe refuses
# __attribute__, the shim's __extension__ statement expression in sigsetjmp,
# __atomic_* builtins). Under clang-cl, (1) the GNU
# constructs that are not single tokens are errors, and (2) msvc_standin_lint
# (below, after the targets) preprocesses every bridge translation unit and
# fails on any GNU-only token left in a bridge file, and reads clang's AST of
# each unit for a reinterpret_cast from an integer to its own type (clang-cl
# accepts it, cl.exe refuses it: C2440). Shared sources spell those
# through include/ck3_compiler.h; test/check_msvc_portable.py (ctest, every
# Linux build) reads the same rule off the source. What neither can see:
# cl.exe's other front-end differences (two-phase lookup corners, constexpr
# limits, overload resolution); only the public leg can.
set(CK3_MSVC_STANDIN OFF)
if(CK3_PLATFORM STREQUAL "windows" AND MSVC AND CMAKE_CXX_COMPILER_ID STREQUAL "Clang")
    set(CK3_MSVC_STANDIN ON)
    set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
    set(CK3_MSVC_STANDIN_FLAGS -Werror=gnu-statement-expression -Werror=gnu-conditional-omitted-operand
        -Werror=gnu-case-range -Werror=gnu-label-as-value -Werror=vla -Werror=c++20-designator
        -Werror=gnu-designator -Werror=zero-length-array)
    add_compile_options("$<$<COMPILE_LANGUAGE:CXX>:${CK3_MSVC_STANDIN_FLAGS}>")
    message(STATUS "ck3 MSVC stand-in: clang-cl with cl.exe's GNU refusals (msvc_standin_lint)")
endif()

# THE WINDOWS CELLS, one declaration for three readers. Each name <c> here is
#   src/os/windows/<c>.cpp            compiled into ck3_os on windows
#   src/os/test/test_os_win_<c>.cpp   its engine-free test (ctest name
#                                     test_os_win_<c>; the ADR's "P2 cell
#                                     status" table names the same tests)
#   CK3_OS_CELL_<C>                   defined for test_os_stubs[_windows], so
#                                     the stub contract stops asserting a
#                                     refusal the cell no longer gives
# Every os.h entry point not covered by a cell stays a typed refusal in
# src/os/windows/stubs.cpp, which Linux keeps compiling as strict C++17.
# One exception, session_pass: ONE cell for both platforms,
# src/os/session_pass.cpp, tested by src/os/test/test_os_session_pass.cpp
# (ctest test_os_win_session_pass here, test_os_linux_session_pass on linux).
# game_logs: the game's debug.log/error.log by its open handles, the
# script action layer's read-back; its test is shared with linux too
# (src/os/test/test_os_game_logs.cpp; test_os_linux_game_logs there).
set(CK3_WIN_CELLS process entry image identity safe_read threads paths write_protected transport exec_alloc guarded watchdog session_pass game_logs)
set(CK3_WIN_CELL_DEFS "")
foreach(_c ${CK3_WIN_CELLS})
    string(TOUPPER "${_c}" _C)
    list(APPEND CK3_WIN_CELL_DEFS CK3_OS_CELL_${_C})
endforeach()
# Portable helpers (standard C++17, no platform header) and their tests, which
# build and run on every platform: src/os/test/test_os_<t>.cpp.
set(CK3_OS_PORTABLE src/os/os_common.cpp src/os/pe_image.cpp src/os/sha256.cpp src/os/win_paths.cpp src/os/game_logs.cpp)
set(CK3_OS_PORTABLE_TESTS pe_image sha256 win_paths_rules format_fixed2)

if(CK3_PLATFORM STREQUAL "linux")
    add_library(ck3_os STATIC src/os/os_common.cpp src/os/linux/os_linux.cpp src/os/session_pass.cpp)
    # The adapters forward to bridge code (bridge.h, instance_paths.cpp,
    # build_id_witness.cpp); a consumer links those sources itself, so ck3_os
    # never carries a second copy of them.
    target_compile_definitions(ck3_os PRIVATE _GNU_SOURCE)
elseif(CK3_PLATFORM STREQUAL "windows")
    set(_cells "")
    foreach(_c ${CK3_WIN_CELLS})
        if(_c STREQUAL "session_pass")
            list(APPEND _cells src/os/session_pass.cpp)   # shared with linux
        else()
            list(APPEND _cells src/os/windows/${_c}.cpp)
        endif()
    endforeach()
    add_library(ck3_os STATIC ${CK3_OS_PORTABLE} src/os/windows/stubs.cpp
        src/os/windows/common.cpp src/os/windows/identity_gate.cpp ${_cells})
    set_target_properties(ck3_os PROPERTIES CXX_EXTENSIONS OFF)
    target_compile_definitions(ck3_os PRIVATE WIN32_LEAN_AND_MEAN NOMINMAX UNICODE _UNICODE)
    # The transport cell (and its test, which links ck3_os) needs Winsock.
    target_link_libraries(ck3_os PUBLIC ws2_32)
    # ck3_bridge_win: the Windows bridge DLL, built as msacm32.dll (ADR 0001
    # phase P4). It is the platform layer, the msacm32.dll proxy
    # (src/os/windows/proxy.cpp: one forward per export of the real DLL) and
    # DllMain + the init thread that runs the identity gate
    # (src/os/windows/dll_main.cpp). The DLL exports ONLY the forwards: the
    # .def below is generated from the export list, one declaration for three
    # readers (this .def, proxy.cpp's forwards, the post-build check).
    set(CK3_PROXY_LISTS
        ${CMAKE_CURRENT_SOURCE_DIR}/src/os/windows/acm_exports.h)
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${CK3_PROXY_LISTS})
    set(_def "LIBRARY msacm32.dll\nEXPORTS\n")
    set(_n 0)
    foreach(_l ${CK3_PROXY_LISTS})
        file(STRINGS ${_l} _xs REGEX "^X\\([A-Za-z0-9_]+, *[0-9]+\\)")
        foreach(_x ${_xs})
            string(REGEX REPLACE "^X\\(([A-Za-z0-9_]+),.*" "\\1" _name "${_x}")
            string(APPEND _def "    ${_name}=ck3proxy_${_name}\n")
            math(EXPR _n "${_n} + 1")
        endforeach()
    endforeach()
    if(_n LESS 42)
        message(FATAL_ERROR "proxy export list: parsed ${_n} names from ${CK3_PROXY_LISTS}, want at least 42")
    endif()
    file(GENERATE OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/ck3_proxy.def CONTENT "${_def}")
    add_library(ck3_bridge_win SHARED src/os/windows/dll_main.cpp src/os/windows/proxy.cpp
        ${CMAKE_CURRENT_BINARY_DIR}/ck3_proxy.def)
    target_link_libraries(ck3_bridge_win PRIVATE ck3_os)
    target_compile_definitions(ck3_bridge_win PRIVATE WIN32_LEAN_AND_MEAN NOMINMAX UNICODE _UNICODE)
    target_compile_options(ck3_bridge_win PRIVATE ${CK3_OS_WARNINGS})
    # The file is msacm32.dll; its import library keeps the target's name so
    # it can never shadow the SDK's msacm32.lib.
    set_target_properties(ck3_bridge_win PROPERTIES CXX_EXTENSIONS OFF
        OUTPUT_NAME msacm32 ARCHIVE_OUTPUT_NAME ck3_bridge_win)

    # ── ADR 0001 P5: the bridge core on Windows (observe-only) ──────────────
    # The Linux bridge sources, compiled with clang-cl/MSVC against
    #   src/os/windows/posix/   a POSIX subset on Win32 and the os:: cells
    #                           (ck3_posix.h says, per name, real or refuses)
    #   <build>/win_offsets/    ck3_offsets.h with Windows values, generated by
    #                           re/scripts/windows/gen_win_offsets.py from the
    #                           Linux header, ck3_offsets_win.h and the P3
    #                           probe reports (report.json: the rule per constant)
    # and linked into msacm32.dll, whose init thread calls ck3_bridge_start()
    # after the identity gate matched.
    # The core needs the Windows offsets, from one of two sources:
    #   research tree: the inputs (the generator, the annotated ck3_offsets_win.h, the
    #     P3 probe reports); ck3_offsets.h with Windows values is generated at build;
    #   public export: the two headers release/export.py GENERATED from those inputs
    #     (re/offsets/windows/ck3_offsets.generated.h and a ck3_offsets_win.h without
    #     the research annotations), used as they are.
    # A tree with neither builds the P4 DLL: the identity gate and the forwards,
    # nothing started on match. Said at configure time, never silently.
    set(_win_core_inputs
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/scripts/windows/gen_win_offsets.py
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/scripts/windows/layout_probe.py
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets/windows/ck3_offsets_win.h
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/findings/windows/p3_probe_867_pair.json
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/findings/windows/p3_probe_867_07_09_pair.json)
    set(_win_pregen ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets/windows/ck3_offsets.generated.h)
    set(_win_have_inputs ON)
    foreach(_f ${_win_core_inputs})
        if(NOT EXISTS ${_f})
            set(_win_have_inputs OFF)
            set(_win_missing ${_f})
        endif()
    endforeach()
    if(_win_have_inputs)
        set(_win_core_default ON)
    elseif(EXISTS ${_win_pregen} AND EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets/windows/ck3_offsets_win.h)
        set(_win_core_default ON)
        message(STATUS "ck3 Windows bridge core: the generated offset headers (re/offsets/windows/)")
    else()
        set(_win_core_default OFF)
        message(STATUS "ck3 Windows bridge core: OFF by default, ${_win_missing} is not in this tree "
                       "and no generated offset headers either (msacm32.dll is the P4 identity gate only)")
    endif()
    option(CK3_WIN_BRIDGE_CORE "Build the bridge core into msacm32.dll (ADR 0001 P5)" ${_win_core_default})
    if(CK3_WIN_BRIDGE_CORE)
        if(NOT _win_core_default)
            message(FATAL_ERROR "CK3_WIN_BRIDGE_CORE=ON needs ${_win_missing}, or the generated "
                                "re/offsets/windows/ck3_offsets.generated.h and ck3_offsets_win.h")
        endif()
        find_package(Python3 REQUIRED COMPONENTS Interpreter)
        set(_reo ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets)
        set(_wo ${CMAKE_CURRENT_BINARY_DIR}/win_offsets)
        if(CK3_TARGET)
            # -DCK3_TARGET=1_21_2: the same names with that build's Windows values
            # (re/offsets/builds/<build>_windows.json over the build's Linux header).
            set(_ready ${_reo}/targets/${CK3_TARGET}/windows)     # the public tree carries them made
            if(NOT _win_have_inputs AND NOT EXISTS ${_ready}/ck3_offsets.h)
                message(FATAL_ERROR "CK3_TARGET=${CK3_TARGET} needs ${_win_missing}, or the ready headers in re/offsets/targets/")
            endif()
            if(BUILD_BRIDGE_TESTS)
                message(FATAL_ERROR "CK3_TARGET=${CK3_TARGET} builds the library only; leave BUILD_BRIDGE_TESTS off")
            endif()
            set(_pm ${CMAKE_CURRENT_SOURCE_DIR}/../re/scripts/port_match)
            option(CK3_TARGET_INCOMPLETE "Compile although a name the library cannot load without has no value (never to be run)" OFF)
            if(EXISTS ${_ready}/ck3_offsets.h)
                file(COPY ${_ready}/ DESTINATION ${_wo})
            else()
            file(GLOB _readings CONFIGURE_DEPENDS ${_reo}/builds/${CK3_TARGET}*.json
                ${_pm}/../../investigations/*/*.json)
            set(_tgt ${_wo}/ck3_offsets.h ${_wo}/windows/ck3_offsets_win.h ${_wo}/offset_version.h
                ${_wo}/pinned_identity_target.h ${_wo}/build_gates.h ${_wo}/report.json)
            add_custom_command(
                OUTPUT ${_tgt}
                COMMAND ${Python3_EXECUTABLE} ${_pm}/gen_win_build_offsets.py --build ${CK3_TARGET} --out ${_wo} $<$<BOOL:${CK3_TARGET_INCOMPLETE}>:--incomplete>
                COMMAND ${CMAKE_COMMAND} -E touch ${_tgt}
                COMMAND_EXPAND_LISTS
                DEPENDS ${_pm}/gen_win_build_offsets.py ${_pm}/gen_build_offsets.py ${_win_core_inputs} ${_readings}
                    ${CMAKE_CURRENT_SOURCE_DIR}/src/os/windows/recipes.inc ${CMAKE_CURRENT_SOURCE_DIR}/src/os/windows/recipes_${CK3_TARGET}.inc
                    ${_reo}/ck3_offsets.h ${_reo}/offset_version.h ${_reo}/ck3_offsets_${CK3_TARGET}.h ${CMAKE_CURRENT_SOURCE_DIR}/src/os/windows/pinned_identity.h
                COMMENT "Generating the Windows headers for CK3 ${CK3_TARGET}")
            endif()
        elseif(_win_have_inputs)
            set(_ref ${CMAKE_CURRENT_SOURCE_DIR}/../re/findings/windows)
            set(_gen ${CMAKE_CURRENT_SOURCE_DIR}/../re/scripts/windows/gen_win_offsets.py)
            set(_probes ${_ref}/p3_probe_867_pair.json ${_ref}/p3_probe_867_07_09_pair.json)
            add_custom_command(
                OUTPUT ${_wo}/ck3_offsets.h ${_wo}/report.json
                COMMAND ${Python3_EXECUTABLE} -I ${_gen}
                    --linux ${_reo}/ck3_offsets.h --windows ${_reo}/windows/ck3_offsets_win.h
                    --probe ${_ref}/p3_probe_867_pair.json --probe ${_ref}/p3_probe_867_07_09_pair.json
                    --recipes ${CMAKE_CURRENT_SOURCE_DIR}/src/os/windows/recipes.inc
                    --out ${_wo}/ck3_offsets.h --report ${_wo}/report.json
                DEPENDS ${_gen} ${CMAKE_CURRENT_SOURCE_DIR}/src/os/windows/recipes.inc ${CMAKE_CURRENT_SOURCE_DIR}/../re/scripts/windows/layout_probe.py
                    ${_reo}/ck3_offsets.h ${_reo}/windows/ck3_offsets_win.h ${_probes}
                COMMENT "Generating the Windows ck3_offsets.h")
        else()
            # The export generated it; the build only puts it where the sources
            # resolve "ck3_offsets.h" first.
            add_custom_command(
                OUTPUT ${_wo}/ck3_offsets.h
                COMMAND ${CMAKE_COMMAND} -E copy ${_win_pregen} ${_wo}/ck3_offsets.h
                DEPENDS ${_win_pregen}
                COMMENT "Using the generated Windows ck3_offsets.h")
        endif()
        add_custom_target(gen_win_offsets DEPENDS ${_wo}/ck3_offsets.h)
        if(CK3_TARGET)
            add_dependencies(ck3_os gen_win_offsets)     # the identity gate's pin
            target_include_directories(ck3_os BEFORE PRIVATE ${_wo})
            target_compile_definitions(ck3_os PUBLIC CK3_TARGET_BUILD=1 CK3_TARGET_${CK3_TARGET}=1)
            add_dependencies(ck3_bridge_win gen_win_offsets)
            target_include_directories(ck3_bridge_win BEFORE PRIVATE ${_wo})
        endif()
        add_custom_target(gen_provenance_win ALL
            COMMAND ${CMAKE_COMMAND} -DOUT=${CMAKE_CURRENT_BINARY_DIR}/build_provenance.h
                -DSRCDIR=${CMAKE_CURRENT_SOURCE_DIR} -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/gen_provenance.cmake
            BYPRODUCTS ${CMAKE_CURRENT_BINARY_DIR}/build_provenance.h)

        set(_core_srcs ${CK3_BRIDGE_SOURCES})
        list(REMOVE_ITEM _core_srcs src/launcher_bypass.cpp)   # execve interposition: the proxy DLL replaces it
        add_library(ck3_bridge_core_win STATIC ${_core_srcs} src/os/windows/posix/posix_shim.cpp
            src/os/windows/recipes.cpp)
        add_dependencies(ck3_bridge_core_win gen_win_offsets gen_provenance_win)
        target_include_directories(ck3_bridge_core_win BEFORE PRIVATE
            ${CMAKE_CURRENT_SOURCE_DIR}/src/os/windows/posix
            ${_wo}
            ${CMAKE_CURRENT_BINARY_DIR}
            ${CMAKE_CURRENT_SOURCE_DIR}/include
            ${_reo}
            ${CMAKE_CURRENT_SOURCE_DIR}/third_party)
        target_compile_definitions(ck3_bridge_core_win PRIVATE WIN32_LEAN_AND_MEAN NOMINMAX _CRT_SECURE_NO_WARNINGS
            _CRT_NONSTDC_NO_DEPRECATE)
        # The POSIX additions reach every translation unit by force-include, not by
        # shadowing CRT header names (<string.h>, <time.h>, ... then #include_next):
        # cl.exe has no #include_next (C1021 on the public CI's first real-MSVC run;
        # clang-cl has it, so the cross build never saw it). No shim header shares a
        # name with a UCRT header (tests/test_no_crt_shadowing.py in the public tree).
        set(_ck3_posix_fi "$<$<COMPILE_LANGUAGE:CXX>:/FI${CMAKE_CURRENT_SOURCE_DIR}/src/os/windows/posix/ck3_posix.h>")
        target_compile_options(ck3_bridge_core_win PRIVATE ${_ck3_posix_fi})
        target_link_libraries(ck3_bridge_core_win PUBLIC ck3_os bcrypt)
        # Zydis from the pinned source archive (the vendored lib64/ is Linux).
        include(FetchContent)
        FetchContent_Declare(zycore
            URL      https://github.com/zyantific/zycore-c/archive/75a36c45ae1ad382b0f4e0ede0af84c11ee69928.tar.gz
            URL_HASH SHA256=c24ebd402d0ce83cd54f08e68189e68d54e3b5938f65ca972dfdbac89757139b
            SOURCE_SUBDIR _populate_only)
        FetchContent_MakeAvailable(zycore)
        FetchContent_Declare(zydis
            URL      https://github.com/zyantific/zydis/archive/9bfadd6a55fc92dbd37fa3ba089bf8b36622df4f.tar.gz
            URL_HASH SHA256=2c168a83fc9f67c5abec287fde50d2b016757f159db8bf46aac138126d504edc)
        set(ZYAN_ZYCORE_PATH "${zycore_SOURCE_DIR}" CACHE PATH "" FORCE)
        set(ZYDIS_BUILD_TOOLS OFF CACHE BOOL "" FORCE)
        set(ZYDIS_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
        set(ZYDIS_BUILD_DOXYGEN OFF CACHE BOOL "" FORCE)
        set(ZYAN_FORCE_ASSERTS OFF CACHE BOOL "" FORCE)
        FetchContent_MakeAvailable(zydis)
        target_link_libraries(ck3_bridge_core_win PUBLIC Zydis)
        target_link_libraries(ck3_bridge_win PRIVATE ck3_bridge_core_win)
        # A PDB for msacm32.dll (the recovered-fault log names RIPs as dll+RVA;
        # llvm-symbolizer turns them into functions). CodeView on these two targets
        # only: the identity tests keep their own (no-debug) builds.
        # The build host's folders stay out of __FILE__.
        if(CMAKE_CXX_COMPILER_ID STREQUAL "Clang")
            get_filename_component(_top ${CMAKE_CURRENT_SOURCE_DIR}/.. ABSOLUTE)
            foreach(_t Zydis Zycore ck3_os ck3_bridge_core_win ck3_bridge_win)
                target_compile_options(${_t} PRIVATE "/clang:-fmacro-prefix-map=${FETCHCONTENT_BASE_DIR}/="
                    "/clang:-fmacro-prefix-map=${_top}/=")
            endforeach()
        endif()
        target_compile_options(ck3_bridge_core_win PRIVATE /Z7)
        target_compile_options(ck3_bridge_win PRIVATE /Z7)
        target_link_options(ck3_bridge_win PRIVATE /DEBUG /PDBALTPATH:%_PDB%)   # the file names its symbols by name, not by the folder it was built in
        # A printf/scanf argument wider than its conversion is an error here: LLP64
        # `long` is 32 bits, so "%lx" with a uintptr_t logs the low half of an
        # address ("base=0x40000000" for 0x140000000). The shared sources spell
        # 64-bit conversions with <cinttypes> (PRIxPTR, PRIx64, PRIu64, PRId64,
        # SCNxPTR), which expand to the same "l" conversions on Linux, so the Linux
        # binary is unchanged. cl.exe: C4477; clang-cl: -Wformat (format-security
        # stays a warning: fault_site.h's ladder formats through a non-literal).
        if(CMAKE_CXX_COMPILER_ID STREQUAL "Clang")
            target_compile_options(ck3_bridge_core_win PRIVATE -Werror=format -Wno-error=format-security)
        else()
            target_compile_options(ck3_bridge_core_win PRIVATE /we4477)
        endif()
        if(BUILD_BRIDGE_TESTS)
            # The shim's fault recovery in the bridge's inline-query shape.
            add_executable(test_os_win_posix_recovery src/os/test/test_os_win_posix_recovery.cpp
                src/os/windows/posix/posix_shim.cpp)
            target_include_directories(test_os_win_posix_recovery BEFORE PRIVATE
                ${CMAKE_CURRENT_SOURCE_DIR}/src/os/windows/posix ${CMAKE_CURRENT_SOURCE_DIR}/include)
            target_compile_definitions(test_os_win_posix_recovery PRIVATE WIN32_LEAN_AND_MEAN NOMINMAX)
            target_compile_options(test_os_win_posix_recovery PRIVATE ${_ck3_posix_fi})
            target_link_libraries(test_os_win_posix_recovery PRIVATE ck3_os)
            add_test(NAME test_os_win_posix_recovery COMMAND test_os_win_posix_recovery)
            # The not_on_windows rows against the GENERATED Windows offsets.
            add_executable(test_win_anchor_refusal test/test_win_anchor_refusal.cpp)
            add_dependencies(test_win_anchor_refusal gen_win_offsets)
            target_include_directories(test_win_anchor_refusal BEFORE PRIVATE ${_wo}
                ${CMAKE_CURRENT_SOURCE_DIR}/include)
            add_test(NAME test_win_anchor_refusal COMMAND test_win_anchor_refusal)
            # The console call under the game's guard: the model shared with Linux, then the Windows lock reading; with
            # -DCK3_WIN_GAME_EXE=<pinned ck3.exe> also the game's own guard functions (mapped, never started).
            add_executable(test_game_state_hold test/test_game_state_hold.cpp)
            target_include_directories(test_game_state_hold PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
            add_test(NAME test_game_state_hold COMMAND test_game_state_hold)
            add_executable(test_win_game_state_hold test/test_win_game_state_hold.cpp)
            target_include_directories(test_win_game_state_hold PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include
                ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets)
            target_compile_definitions(test_win_game_state_hold PRIVATE WIN32_LEAN_AND_MEAN NOMINMAX)
            # out of the game image's preferred base: Wine maps it without its relocations otherwise
            target_link_options(test_win_game_state_hold PRIVATE /BASE:0x200000000 /DYNAMICBASE:NO /FIXED)
            add_test(NAME test_win_game_state_hold COMMAND test_win_game_state_hold)
            if(CK3_WIN_GAME_EXE)
                add_test(NAME test_win_game_state_hold_game COMMAND test_win_game_state_hold ${CK3_WIN_GAME_EXE})
            endif()
        endif()
        target_compile_definitions(ck3_bridge_win PRIVATE CK3_WIN_BRIDGE_CORE=1)
    endif()
else()
    add_library(ck3_os STATIC ${CK3_OS_PORTABLE} src/os/${CK3_PLATFORM}/stubs.cpp)
    set_target_properties(ck3_os PROPERTIES CXX_EXTENSIONS OFF)
endif()
target_include_directories(ck3_os PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
target_compile_options(ck3_os PRIVATE ${CK3_OS_WARNINGS})

if(BUILD_BRIDGE_TESTS)
    enable_testing()
    foreach(_t ${CK3_OS_PORTABLE_TESTS})
        add_executable(test_os_${_t} src/os/test/test_os_${_t}.cpp ${CK3_OS_PORTABLE})
        target_include_directories(test_os_${_t} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
        set_target_properties(test_os_${_t} PROPERTIES CXX_EXTENSIONS OFF)
        target_compile_options(test_os_${_t} PRIVATE ${CK3_OS_WARNINGS})
        add_test(NAME test_os_${_t} COMMAND test_os_${_t})
    endforeach()
    if(CK3_PLATFORM STREQUAL "linux")
        find_package(Threads REQUIRED)
        add_executable(test_os_linux_adapters
            src/os/test/test_os_linux_adapters.cpp
            src/instance_paths.cpp
            src/build_id_witness.cpp
        )
        target_link_libraries(test_os_linux_adapters PRIVATE ck3_os Threads::Threads ${CMAKE_DL_LIBS})
        target_compile_definitions(test_os_linux_adapters PRIVATE
            CK3_BRIDGE_VERSION_SCRIPT="${CMAKE_CURRENT_SOURCE_DIR}/bridge.version")
        target_compile_options(test_os_linux_adapters PRIVATE -O2 ${CK3_OS_WARNINGS})
        # ck3 is PIE; the image-base checks need a PIE main executable too.
        target_link_options(test_os_linux_adapters PRIVATE -pie)
        add_test(NAME test_os_linux_adapters COMMAND test_os_linux_adapters)

        # The session-pass cell, the one libck3_bridge.so routes through: the
        # rows test_os_win_session_pass runs under wine, at the Linux layout
        # (ck3::dispatch_mgr) with a pthread mutex.
        add_executable(test_os_linux_session_pass src/os/test/test_os_session_pass.cpp)
        target_include_directories(test_os_linux_session_pass PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets)
        target_link_libraries(test_os_linux_session_pass PRIVATE ck3_os Threads::Threads)
        target_compile_definitions(test_os_linux_session_pass PRIVATE _GNU_SOURCE)
        target_compile_options(test_os_linux_session_pass PRIVATE ${CK3_OS_WARNINGS})
        add_test(NAME test_os_linux_session_pass COMMAND test_os_linux_session_pass)
        # The game-log finder, the same rows test_os_win_game_logs runs under wine.
        add_executable(test_os_linux_game_logs src/os/test/test_os_game_logs.cpp
            src/os/game_logs.cpp src/os/linux/game_logs.cpp)
        target_include_directories(test_os_linux_game_logs PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
        target_compile_definitions(test_os_linux_game_logs PRIVATE _GNU_SOURCE)
        target_compile_options(test_os_linux_game_logs PRIVATE ${CK3_OS_WARNINGS})
        add_test(NAME test_os_linux_game_logs COMMAND test_os_linux_game_logs)

        # The Windows path rules and instance_paths.cpp must refuse the same
        # ids. Linux-only (it forks to set the environment per case).
        add_executable(test_os_win_paths_pin
            src/os/test/test_os_win_paths_pin.cpp
            src/os/win_paths.cpp
            src/instance_paths.cpp
        )
        target_include_directories(test_os_win_paths_pin PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
        target_link_libraries(test_os_win_paths_pin PRIVATE Threads::Threads ${CMAKE_DL_LIBS})
        target_compile_definitions(test_os_win_paths_pin PRIVATE _GNU_SOURCE)
        target_compile_options(test_os_win_paths_pin PRIVATE ${CK3_OS_WARNINGS})
        add_test(NAME test_os_win_paths_pin COMMAND test_os_win_paths_pin)

        foreach(_p windows macos)
            add_executable(test_os_stubs_${_p}
                src/os/test/test_os_stubs.cpp
                src/os/os_common.cpp
                src/os/${_p}/stubs.cpp
            )
            target_include_directories(test_os_stubs_${_p} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
            target_compile_definitions(test_os_stubs_${_p} PRIVATE CK3_OS_EXPECT_PLATFORM="${_p}")
            set_target_properties(test_os_stubs_${_p} PROPERTIES CXX_EXTENSIONS OFF)
            target_compile_options(test_os_stubs_${_p} PRIVATE -pedantic-errors -Werror ${CK3_OS_WARNINGS})
            add_test(NAME test_os_stubs_${_p} COMMAND test_os_stubs_${_p})
        endforeach()
        target_compile_definitions(test_os_stubs_windows PRIVATE ${CK3_WIN_CELL_DEFS})
    else()
        add_executable(test_os_stubs src/os/test/test_os_stubs.cpp)
        target_link_libraries(test_os_stubs PRIVATE ck3_os)
        target_compile_definitions(test_os_stubs PRIVATE CK3_OS_EXPECT_PLATFORM="${CK3_PLATFORM}")
        if(CK3_PLATFORM STREQUAL "windows")
            target_compile_definitions(test_os_stubs PRIVATE ${CK3_WIN_CELL_DEFS})
        endif()
        set_target_properties(test_os_stubs PROPERTIES CXX_EXTENSIONS OFF)
        target_compile_options(test_os_stubs PRIVATE ${CK3_OS_WARNINGS})
        add_test(NAME test_os_stubs COMMAND test_os_stubs)
    endif()
    if(CK3_PLATFORM STREQUAL "windows")
        foreach(_c ${CK3_WIN_CELLS})
            if(_c STREQUAL "session_pass")
                add_executable(test_os_win_${_c} src/os/test/test_os_session_pass.cpp)   # shared with linux
                # the layout the bridge reads (ck3_win::struct_layout::SESSION_*)
                target_include_directories(test_os_win_${_c} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets/windows)
            else()
                if(_c STREQUAL "game_logs")
                    add_executable(test_os_win_${_c} src/os/test/test_os_game_logs.cpp)  # shared with linux
                else()
                    add_executable(test_os_win_${_c} src/os/test/test_os_win_${_c}.cpp)
                endif()
            endif()
            target_link_libraries(test_os_win_${_c} PRIVATE ck3_os)
            target_compile_definitions(test_os_win_${_c} PRIVATE WIN32_LEAN_AND_MEAN NOMINMAX UNICODE _UNICODE)
            set_target_properties(test_os_win_${_c} PROPERTIES CXX_EXTENSIONS OFF)
            target_compile_options(test_os_win_${_c} PRIVATE ${CK3_OS_WARNINGS})
            add_test(NAME test_os_win_${_c} COMMAND test_os_win_${_c})
        endforeach()
        # identity: the witnesses (dbghelp, ole32, CNG, psapi); built once with
        # an RSDS record (/DEBUG) and once without, so both keys are exercised.
        target_link_libraries(test_os_win_identity PRIVATE dbghelp ole32 bcrypt psapi)
        target_link_options(test_os_win_identity PRIVATE /DEBUG)
        add_executable(test_os_win_identity_nodebug src/os/test/test_os_win_identity.cpp)
        target_link_options(test_os_win_identity_nodebug PRIVATE /DEBUG:NONE)   # CMake adds /debug to an optimised build
        target_link_libraries(test_os_win_identity_nodebug PRIVATE ck3_os dbghelp ole32 bcrypt psapi)
        target_compile_definitions(test_os_win_identity_nodebug PRIVATE
            CK3_EXPECT_NO_RSDS WIN32_LEAN_AND_MEAN NOMINMAX UNICODE _UNICODE)
        target_compile_options(test_os_win_identity_nodebug PRIVATE ${CK3_OS_WARNINGS})
        add_test(NAME test_os_win_identity_nodebug COMMAND test_os_win_identity_nodebug)

        # P4: the identity gate on synthetic identities (pure).
        add_executable(test_os_win_identity_gate src/os/test/test_os_win_identity_gate.cpp)
        target_link_libraries(test_os_win_identity_gate PRIVATE ck3_os)
        set_target_properties(test_os_win_identity_gate PROPERTIES CXX_EXTENSIONS OFF)
        target_compile_options(test_os_win_identity_gate PRIVATE ${CK3_OS_WARNINGS})
        add_test(NAME test_os_win_identity_gate COMMAND test_os_win_identity_gate)

        # P4: the built DLL, loaded by two hosts from one source, each beside
        # its own copy named msacm32.dll: a plain exe (inert) and an exe named
        # ck3.exe that is not the pinned build (REFUSED).
        foreach(_h load host)
            add_executable(test_os_win_proxy_${_h} src/os/test/test_os_win_proxy_load.cpp)
            target_compile_definitions(test_os_win_proxy_${_h} PRIVATE WIN32_LEAN_AND_MEAN NOMINMAX UNICODE _UNICODE)
            set_target_properties(test_os_win_proxy_${_h} PROPERTIES CXX_EXTENSIONS OFF)
            target_compile_options(test_os_win_proxy_${_h} PRIVATE ${CK3_OS_WARNINGS})
            add_dependencies(test_os_win_proxy_${_h} ck3_bridge_win)
        endforeach()
        # test_os_win_proxy_load sits beside the built msacm32.dll itself. The
        # ck3.exe host gets a copy that is re-taken whenever the DLL relinks
        # (a POST_BUILD copy on the test exe would go stale: the exe does not
        # relink when only the DLL changes, and the test would grade the old DLL).
        set(_ph ${CMAKE_CURRENT_BINARY_DIR}/proxyhost)
        # $<1:...>: a multi-config generator (Visual Studio, the public
        # windows-latest leg) appends <Config>/ to a plain directory, which put
        # ck3.exe in proxyhost/Release/ away from proxyhost/msacm32.dll
        # (LoadLibraryW error 126); a generator expression stops the append.
        set_target_properties(test_os_win_proxy_host PROPERTIES OUTPUT_NAME ck3 RUNTIME_OUTPUT_DIRECTORY $<1:${_ph}>)
        add_custom_command(OUTPUT ${_ph}/msacm32.dll
            COMMAND ${CMAKE_COMMAND} -E make_directory ${_ph}
            COMMAND ${CMAKE_COMMAND} -E copy $<TARGET_FILE:ck3_bridge_win> ${_ph}/msacm32.dll
            DEPENDS ck3_bridge_win $<TARGET_FILE:ck3_bridge_win>
            COMMENT "proxyhost/msacm32.dll <- the built ck3_bridge_win")
        add_custom_target(test_os_win_proxy_host_dll ALL DEPENDS ${_ph}/msacm32.dll)
        add_dependencies(test_os_win_proxy_host test_os_win_proxy_host_dll)
        add_test(NAME test_os_win_proxy_load COMMAND test_os_win_proxy_load inert)
        add_test(NAME test_os_win_proxy_refused COMMAND test_os_win_proxy_host refused)
        # Wine resolves a DLL named msacm32.dll to its builtin unless told
        # native-first, exactly as the Proton recipe does. Harmless on Windows.
        set_tests_properties(test_os_win_proxy_load test_os_win_proxy_refused PROPERTIES
            ENVIRONMENT "WINEDLLOVERRIDES=msacm32=n,b")
        # The export table of the built DLL == the list (another reader: the
        # generator's own PE parser), both directions.
        find_package(Python3 COMPONENTS Interpreter)
        if(Python3_Interpreter_FOUND)
            add_test(NAME test_os_win_proxy_exports
                COMMAND ${Python3_EXECUTABLE} -I
                    ${CMAKE_CURRENT_SOURCE_DIR}/src/os/windows/gen_exports.py --check
                    $<TARGET_FILE:ck3_bridge_win> ${CK3_PROXY_LISTS})
        endif()
    endif()
endif()

# The MSVC stand-in's token check (see CK3_MSVC_STANDIN above): runs on every
# build, after the generated headers exist, and fails the build like cl.exe would.
# Here, before the platform layer's return(): a Windows configure ends there.
if(CK3_MSVC_STANDIN)
    find_package(Python3 REQUIRED COMPONENTS Interpreter)
    add_custom_target(msvc_standin_lint ALL
        COMMAND ${Python3_EXECUTABLE} -I ${CMAKE_CURRENT_SOURCE_DIR}/cmake/msvc_standin_lint.py
            --compdb ${CMAKE_BINARY_DIR}/compile_commands.json --root ${CMAKE_CURRENT_SOURCE_DIR}
        COMMENT "msvc_standin_lint: no GNU-only token, no same-type reinterpret_cast in the bridge sources"
        VERBATIM)
    if(TARGET gen_win_offsets)
        add_dependencies(msvc_standin_lint gen_win_offsets gen_provenance_win)
    endif()
endif()

if(NOT CK3_PLATFORM STREQUAL "linux")
    return()   # windows/macos: the platform layer is all there is to build
endif()
# ═════════════════════════════════════════════════════════════════════════════
# PLATFORM LAYER — END
# ═════════════════════════════════════════════════════════════════════════════

# Build as shared library (.so) for LD_PRELOAD injection
add_library(ck3_bridge SHARED ${CK3_BRIDGE_SOURCES})
# The session-pass cell (os::session_pass_*), shared with Windows, where it is
# in ck3_os; libck3_bridge.so does not link ck3_os, so it compiles the cell.
target_sources(ck3_bridge PRIVATE src/os/session_pass.cpp)
# The game-log finder (os/game_logs.h): the Linux cell is the
# /proc/self/fd walk, moved; Windows builds src/os/windows/game_logs.cpp into ck3_os.
target_sources(ck3_bridge PRIVATE src/os/game_logs.cpp src/os/linux/game_logs.cpp)
target_sources(ck3_bridge PRIVATE src/os/sha256.cpp)   # cb_price_file.h

# Build provenance — regenerated every build (git SHA, dirty state, offsets MD5,
# build time) so a deployed .so can always be matched to its source commit.
add_custom_target(gen_provenance ALL
    COMMAND ${CMAKE_COMMAND}
        -DOUT=${CMAKE_CURRENT_BINARY_DIR}/build_provenance.h
        -DSRCDIR=${CMAKE_CURRENT_SOURCE_DIR}
        -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/gen_provenance.cmake
    BYPRODUCTS ${CMAKE_CURRENT_BINARY_DIR}/build_provenance.h
    COMMENT "Generating build provenance header"
)
add_dependencies(ck3_bridge gen_provenance)
target_include_directories(ck3_bridge PRIVATE ${CMAKE_CURRENT_BINARY_DIR})

# The same source for another CK3 build: -DCK3_TARGET=1_21_2. The pinned header's
# names with that build's values come first on the include path (generated from
# re/offsets/builds/<build>.json and ck3_offsets_<build>.h; a name with no reading
# there faults instead of landing on something else). Empty: the pinned build,
# exactly as without this block. The tests are the pinned build's.
if(CK3_TARGET)
    if(BUILD_BRIDGE_TESTS)
        message(FATAL_ERROR "CK3_TARGET=${CK3_TARGET} builds the library only; leave BUILD_BRIDGE_TESTS off")
    endif()
    set(_to ${CMAKE_CURRENT_BINARY_DIR}/target_offsets)
    set(_ro ${CMAKE_CURRENT_SOURCE_DIR}/../re)
    if(EXISTS ${_ro}/offsets/targets/${CK3_TARGET}/linux/ck3_offsets.h)    # the public tree carries them made
        file(COPY ${_ro}/offsets/targets/${CK3_TARGET}/linux/ DESTINATION ${_to})
    else()
    find_package(Python3 REQUIRED COMPONENTS Interpreter)
    add_custom_command(
        OUTPUT ${_to}/report.json ${_to}/ck3_offsets.h ${_to}/offset_version.h
        COMMAND ${Python3_EXECUTABLE} ${_ro}/scripts/port_match/gen_build_offsets.py --build ${CK3_TARGET} --out ${_to}
        COMMAND ${CMAKE_COMMAND} -E touch ${_to}/report.json ${_to}/ck3_offsets.h ${_to}/offset_version.h
        DEPENDS ${_ro}/scripts/port_match/gen_build_offsets.py ${_ro}/scripts/windows/gen_win_offsets.py
                ${_ro}/offsets/ck3_offsets.h ${_ro}/offsets/offset_version.h
                ${_ro}/offsets/ck3_offsets_${CK3_TARGET}.h ${_ro}/offsets/builds/${CK3_TARGET}.json
                ${_ro}/investigations/patch-adapt-1.21.2/product_closure.json
        COMMENT "Generating ck3_offsets.h for CK3 ${CK3_TARGET}")
    endif()
    add_custom_target(gen_target_offsets DEPENDS ${_to}/ck3_offsets.h)
    add_dependencies(ck3_bridge gen_target_offsets)
    target_include_directories(ck3_bridge BEFORE PRIVATE ${_to})
    target_compile_definitions(ck3_bridge PRIVATE CK3_TARGET_BUILD=1 CK3_TARGET_${CK3_TARGET}=1)
endif()

target_include_directories(ck3_bridge PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/include
    ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
    ${CMAKE_CURRENT_SOURCE_DIR}/third_party
)

# We need pthreads for the IPC server thread
find_package(Threads REQUIRED)
target_link_libraries(ck3_bridge PRIVATE Threads::Threads)

# Link dl for dlopen/dlsym (ASLR base resolution)
target_link_libraries(ck3_bridge PRIVATE ${CMAKE_DL_LIBS})

# Zydis 5.0.0 + Zycore 1.5.2. Exactly one header set per build:
#   vendored (default when lib64/ exists): third_party/zydis/lib64 + include/.
#   source (public tree, or -DCK3_ZYDIS_FROM_SOURCE=ON): pinned archives;
#     the vendored include/ is never on the path.
# The pin is the Zydis commit whose include/ matches the vendored headers byte
# for byte (an earlier pin, a95bb71, differs in 7 files). Configure fails if the
# two sets drift apart.
set(ZYDIS_PREFIX ${CMAKE_CURRENT_SOURCE_DIR}/third_party/zydis)
option(CK3_ZYDIS_FROM_SOURCE "Build Zydis from the pinned archive even if lib64/ exists" OFF)
if(EXISTS "${ZYDIS_PREFIX}/lib64/libZydis.a" AND NOT CK3_ZYDIS_FROM_SOURCE)
    target_include_directories(ck3_bridge PRIVATE ${ZYDIS_PREFIX}/include)
    target_link_libraries(ck3_bridge PRIVATE
        ${ZYDIS_PREFIX}/lib64/libZydis.a
        ${ZYDIS_PREFIX}/lib64/libZycore.a
    )
else()
    include(FetchContent)
    if(POLICY CMP0135)
        cmake_policy(SET CMP0135 NEW)   # extracted files get extraction mtime
    endif()
    # Zycore is a submodule of Zydis, so the Zydis archive lacks it. Fetched
    # at the submodule commit; SOURCE_SUBDIR has no CMakeLists.txt, so this
    # only downloads. Zydis adds it through ZYAN_ZYCORE_PATH.
    FetchContent_Declare(zycore
        URL      https://github.com/zyantific/zycore-c/archive/75a36c45ae1ad382b0f4e0ede0af84c11ee69928.tar.gz
        URL_HASH SHA256=c24ebd402d0ce83cd54f08e68189e68d54e3b5938f65ca972dfdbac89757139b
        SOURCE_SUBDIR _populate_only
    )
    FetchContent_MakeAvailable(zycore)
    FetchContent_Declare(zydis
        URL      https://github.com/zyantific/zydis/archive/9bfadd6a55fc92dbd37fa3ba089bf8b36622df4f.tar.gz
        URL_HASH SHA256=2c168a83fc9f67c5abec287fde50d2b016757f159db8bf46aac138126d504edc
    )
    set(ZYAN_ZYCORE_PATH "${zycore_SOURCE_DIR}" CACHE PATH "" FORCE)
    set(ZYDIS_BUILD_TOOLS OFF CACHE BOOL "" FORCE)
    set(ZYDIS_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
    set(ZYDIS_BUILD_DOXYGEN OFF CACHE BOOL "" FORCE)
    set(ZYAN_FORCE_ASSERTS OFF CACHE BOOL "" FORCE)
    FetchContent_MakeAvailable(zydis)
    target_link_libraries(ck3_bridge PRIVATE Zydis)
    # Keep the build dir out of Zydis's assert strings.
    foreach(_zt Zydis Zycore)
        target_compile_options(${_zt} PRIVATE -fmacro-prefix-map=${FETCHCONTENT_BASE_DIR}/=)
    endforeach()

    # Vendored headers present (research checkout): they must equal the
    # fetched ones, or the two build modes compile different decoders.
    file(GLOB_RECURSE _vend_hdrs RELATIVE "${ZYDIS_PREFIX}/include"
        "${ZYDIS_PREFIX}/include/*.h")
    set(_skew "")
    foreach(_h IN LISTS _vend_hdrs)
        if(_h MATCHES "^Zycore/")
            set(_up "${zycore_SOURCE_DIR}/include/${_h}")
        else()
            set(_up "${zydis_SOURCE_DIR}/include/${_h}")
        endif()
        file(MD5 "${ZYDIS_PREFIX}/include/${_h}" _a)
        set(_b "missing")
        if(EXISTS "${_up}")
            file(MD5 "${_up}" _b)
        endif()
        if(NOT _a STREQUAL _b)
            list(APPEND _skew "${_h}")
        endif()
    endforeach()
    if(_skew)
        message(FATAL_ERROR "third_party/zydis/include differs from the pinned "
            "Zydis source in: ${_skew}. Update the pin or the vendored set.")
    endif()
endif()

# Optional: abort bridge init on BuildID mismatch (no signature fallback)
option(CK3_STRICT_BUILD_ID "Hard-fail on BuildID mismatch instead of falling back to signatures" OFF)
if(CK3_STRICT_BUILD_ID)
    target_compile_definitions(ck3_bridge PRIVATE CK3_STRICT_BUILD_ID)
endif()

# _GNU_SOURCE for SIGEV_THREAD_ID, sigev_notify_thread_id, gettid()
target_compile_definitions(ck3_bridge PRIVATE _GNU_SOURCE)

# Link librt for timer_create/timer_settime (SIGALRM watchdog)
target_link_libraries(ck3_bridge PRIVATE rt)

# Optimization: we want the hook functions to be fast
target_compile_options(ck3_bridge PRIVATE -O2 -Wall -Wextra)

# Debug verbs, compiled out unless ON: memory_probe, resolve_global,
# inject_mouse_click, select_observe_default, set_cb_selector_override, query_asked_as_played
# (their registry entries AND handler bodies), plus
# every process VA in a reply. Default OFF; research builds pass
# -DCK3_BRIDGE_DEBUG_VERBS=ON. test_debug_verbs pins the set; the
# raw_pointer_inputs / no_va_output censuses below walk the handlers.
option(CK3_BRIDGE_DEBUG_VERBS "Compile in the debug IPC verbs" OFF)
# B9 defence in depth: every RapidJSON Parse without explicit flags is iterative.
target_compile_definitions(ck3_bridge PRIVATE RAPIDJSON_PARSE_DEFAULT_FLAGS=kParseIterativeFlag)
if(CK3_BRIDGE_DEBUG_VERBS)
    target_compile_definitions(ck3_bridge PRIVATE CK3_BRIDGE_DEBUG_VERBS)
endif()

# Hardening. -U first: some toolchains predefine _FORTIFY_SOURCE.
target_compile_options(ck3_bridge PRIVATE
    -fstack-protector-strong -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=2 -fcf-protection
    # Keep the build host's paths out of __FILE__ (assert strings).
    -fmacro-prefix-map=${CMAKE_CURRENT_SOURCE_DIR}/=bridge/
)
target_link_options(ck3_bridge PRIVATE "LINKER:-z,relro,-z,now")

# Exports: only the exec-family interposers listed in bridge.version.
# Everything else is hidden at compile time; static archives (Zydis) at link.
if(NOT EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/bridge.version)
    message(FATAL_ERROR "bridge/bridge.version is missing (linker version script)")
endif()
set_target_properties(ck3_bridge PROPERTIES
    CXX_VISIBILITY_PRESET hidden
    C_VISIBILITY_PRESET hidden
    VISIBILITY_INLINES_HIDDEN ON
    LINK_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/bridge.version
)
# The interposers must stay default-visible for the version script to export them.
set_source_files_properties(src/launcher_bypass.cpp PROPERTIES
    COMPILE_OPTIONS -fvisibility=default)
target_link_options(ck3_bridge PRIVATE
    "LINKER:--version-script=${CMAKE_CURRENT_SOURCE_DIR}/bridge.version"
    "LINKER:--exclude-libs,ALL"
)

# Don't link against standard C++ runtime startup — we use constructor/destructor attrs
set_target_properties(ck3_bridge PROPERTIES
    OUTPUT_NAME "ck3_bridge"
)

# Install target
install(TARGETS ck3_bridge LIBRARY DESTINATION lib)

# -----------------------------------------------------------------------------
# i386 no-op stub
#
# A tiny 32-bit .so so one LD_PRELOAD list satisfies both Steam's 32-bit shims
# and the 64-bit ck3 binary without ELFCLASS-mismatch warnings. One gcc -m32
# call; -nostdlib + a hand-rolled .init_array, so no 32-bit glibc is needed.
# Built only if the source exists and the compiler can target -m32, so 'all'
# stays green without multilib.
# -----------------------------------------------------------------------------
set(BRIDGE_STUB_SOURCE ${CMAKE_CURRENT_SOURCE_DIR}/src/bridge_stub.c)
set(BRIDGE_STUB_OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/libck3_bridge_stub.so)
set(BRIDGE_STUB_FLAGS -m32 -shared -nostdlib -fPIC -O2 -Wall -Wextra)
set(CK3_BRIDGE_STUB OFF)
if(EXISTS ${BRIDGE_STUB_SOURCE})
    # Probe with the real command: -m32 support is the only unknown.
    execute_process(
        COMMAND ${CMAKE_C_COMPILER} ${BRIDGE_STUB_FLAGS} ${BRIDGE_STUB_SOURCE}
                -o ${CMAKE_CURRENT_BINARY_DIR}/m32_probe.so
        RESULT_VARIABLE _m32_rc OUTPUT_QUIET ERROR_QUIET)
    file(REMOVE ${CMAKE_CURRENT_BINARY_DIR}/m32_probe.so)
    if(_m32_rc EQUAL 0)
        set(CK3_BRIDGE_STUB ON)
    else()
        message(STATUS "ck3_bridge_stub: skipped, compiler cannot build -m32")
    endif()
else()
    message(STATUS "ck3_bridge_stub: skipped, src/bridge_stub.c absent")
endif()

if(CK3_BRIDGE_STUB)
    add_custom_command(
        OUTPUT ${BRIDGE_STUB_OUTPUT}
        COMMAND ${CMAKE_C_COMPILER} ${BRIDGE_STUB_FLAGS}
                ${BRIDGE_STUB_SOURCE} -o ${BRIDGE_STUB_OUTPUT}
        DEPENDS ${BRIDGE_STUB_SOURCE}
        COMMENT "Building i386 stub libck3_bridge_stub.so"
        VERBATIM
    )
    add_custom_target(ck3_bridge_stub ALL DEPENDS ${BRIDGE_STUB_OUTPUT})
    install(FILES ${BRIDGE_STUB_OUTPUT} DESTINATION lib)
endif()

# -----------------------------------------------------------------------------
# Unit tests (opt-in). Currently covers a regression in json_get_string.
# Enable with: cmake -DBUILD_BRIDGE_TESTS=ON ..
# -----------------------------------------------------------------------------
option(BUILD_BRIDGE_TESTS "Build standalone unit tests for bridge helpers" OFF)
if(BUILD_BRIDGE_TESTS)
    # THE STUB SET FOLLOWS THE DEPENDENCY, NOT THE TARGET — and nothing else in
    # this tree writes that down, which cost the merge queue two link failures
    # and one confident wrong diagnosis. A host target's .cpp must DEFINE:
    #   linking session.cpp            -> the six controlled-character globals
    #                                     (g_logfile, g_controlled_mutex,
    #                                     g_controlled_chars, g_controlled_primary,
    #                                     g_controlled_heir, g_agent_mode)
    #   linking world_epoch.cpp too    -> ALSO g_base_addr, g_valid_ranges and
    #                                     g_ranges_mutex, for its guarded reads
    # The first implies the second, because session.cpp reaches
    # world_identity.cpp and that reaches world_epoch.cpp. So adding this
    # variable to a target is only HALF the fix: without the second group the
    # error does not go away, it MOVES to `undefined reference to g_base_addr`.
    # Discoverable only by link failure, which is why it is written here.
    #
    # EVERY host target that links src/session.cpp needs these.
    # session.cpp takes the RESUME decision with the judge_same_save()
    # (ONE identity rule, not a second copy of it), which pulls in the
    # engine-free TUs below. Named once so a new target cannot link session.cpp
    # and silently fail to link — or worse, so a NEGATIVE CONTROL cannot stop
    # compiling, since a compile failure reads as "the control failed", which is
    # what the control is supposed to do.
    #
    # THE COST OF THAT, AND THE TELL. This pulls episode_policy.cpp into targets
    # with nothing to do with the session — acceptance_save_identity and
    # acceptance_world_reset among them. Harmless TODAY, and checked rather than
    # assumed: neither of those references episode_policy at all, so neither can
    # read what another test left in it. What makes it worth a comment is that
    # episode_policy() has set() and init_from_env() but NO reset_for_test(), so
    # the moment a SECOND host target starts READING the policy, the first one to
    # write it wins for the rest of the process. It would present as a test that
    # passes or fails depending on the order lanes run in main() — which is
    # exactly the symptom nobody attributes to a singleton. If that ever
    # happens, the fix is a reset seam on the holder, not a change here.
    set(SESSION_HOST_SOURCES
        src/session.cpp
        src/world_identity.cpp
        src/world_epoch.cpp
        src/personality_world_reset.cpp
        src/personality_persist.cpp
        src/episode_policy.cpp
        src/action_args.cpp
    )
    # The clock-rate meter. PURE — wall time is passed in, so a year of
    # episode runs in a microsecond and no CK3 is needed.
    add_executable(test_clock_rate
        test/test_clock_rate.cpp
        src/clock_rate.cpp
    )
    target_include_directories(test_clock_rate PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(test_clock_rate PRIVATE Threads::Threads)
    target_compile_options(test_clock_rate PRIVATE -O2 -Wall -Wextra)

    add_executable(test_json_helpers
        test/test_json_helpers.cpp
        src/json_helpers.cpp
    )
    target_include_directories(test_json_helpers PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(test_json_helpers PRIVATE Threads::Threads)
    target_compile_options(test_json_helpers PRIVATE -O2 -Wall -Wextra)

    # A council task's seat clone, on the 867 dump's 72 types;
    # the prefix control is the superseded rule and must fail.
    foreach(_v test_council_task_family test_council_task_family_prefix_control)
        add_executable(${_v} test/test_council_task_family.cpp)
        target_include_directories(${_v} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
        target_compile_options(${_v} PRIVATE -O2 -Wall -Wextra)
    endforeach()
    target_compile_definitions(test_council_task_family_prefix_control PRIVATE FAMILY_PREFIX_CONTROL)

    # The per-seat council-task pin (council_pin.h) on the 867
    # dump's character 14859. The control is the superseded read (the id at the
    # CAIStrategy's +0x18) and exits 0 only when exactly its rows 1 and 7a fail.
    foreach(_v test_council_pin test_council_pin_dispatcher_arg_control)
        add_executable(${_v} test/test_council_pin.cpp)
        target_include_directories(${_v} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include
                                                 ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets)
        target_compile_options(${_v} PRIVATE -O2 -Wall -Wextra)
    endforeach()
    target_compile_definitions(test_council_pin_dispatcher_arg_control PRIVATE COUNCIL_PIN_DISPATCHER_ARG_CONTROL)

    # A county council task's target province and its progress word
    # (council_task_target.h), rows from dumps 867 and 1097.
    add_executable(test_council_task_target test/test_council_task_target.cpp)
    target_include_directories(test_council_task_target PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_council_task_target PRIVATE -O2 -Wall -Wextra)

    # The script action layer's fixed templates (script_templates.h).
    # The raw control is the probe's channel (the caller's text is the script)
    # and must fail (WILL_FAIL).
    # A seat's standing answers to its ruler's events (event_rules.h).
    add_executable(test_event_rules test/test_event_rules.cpp)
    target_include_directories(test_event_rules PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_event_rules PRIVATE -O2 -Wall -Wextra)
    add_executable(test_scope_wait test/test_scope_wait.cpp)
    target_include_directories(test_scope_wait PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_scope_wait PRIVATE -O2 -Wall -Wextra)
    # A truce is the character's slot in the pair's relation (truce_read.h).
    add_executable(test_truce_read test/test_truce_read.cpp)
    target_include_directories(test_truce_read PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_truce_read PRIVATE -O2 -Wall -Wextra)
    # A hook's two dates, a trait's likes, an ally who is the spouse (hook_dates.h, trait_compat.h, ally_tally.h).
    add_executable(test_window_facts test/test_window_facts.cpp)
    target_include_directories(test_window_facts PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include
                               ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets)
    target_compile_options(test_window_facts PRIVATE -O2 -Wall -Wextra)
    # What a reason of an opinion is worth today (opinion_value.h).
    add_executable(test_opinion_value test/test_opinion_value.cpp)
    target_include_directories(test_opinion_value PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include
                               ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets)
    target_compile_options(test_opinion_value PRIVATE -O2 -Wall -Wextra)
    # What a read could not see or cut is named in its reply (read_gaps.h).
    add_executable(test_read_gaps test/test_read_gaps.cpp)
    target_include_directories(test_read_gaps PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_read_gaps PRIVATE -O2 -Wall -Wextra)
    # A regiment's days to full strength and a war's total and favoured side (game_defines.h, war_total.h).
    add_executable(test_reply_reckoning test/test_reply_reckoning.cpp)
    target_include_directories(test_reply_reckoning PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_reply_reckoning PRIVATE -O2 -Wall -Wextra)
    # The army order switches, the hold table, the hold hook's drop decision.
    add_executable(test_army_orders test/test_army_orders.cpp)
    target_include_directories(test_army_orders PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_army_orders PRIVATE -O2 -Wall -Wextra)
    # Where an order goes in a holding of CK3 1.21.2, whose places hold districts.
    add_executable(test_holding_districts test/test_holding_districts.cpp)
    target_include_directories(test_holding_districts PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_holding_districts PRIVATE -O2 -Wall -Wextra)
    # The console call under the game's own guard; its control is the bare call, which never ends.
    add_executable(test_game_state_hold test/test_game_state_hold.cpp)
    target_include_directories(test_game_state_hold PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_game_state_hold PRIVATE -O2 -Wall -Wextra)
    find_package(Threads REQUIRED)
    target_link_libraries(test_game_state_hold PRIVATE Threads::Threads)
    # The ruler asked as a played one: scope, answer, tickets, tables (asked_as_played.h).
    add_executable(test_asked_as_played test/test_asked_as_played.cpp)
    target_include_directories(test_asked_as_played PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_asked_as_played PRIVATE -O2 -Wall -Wextra)
    find_package(Threads REQUIRED)
    target_link_libraries(test_asked_as_played PRIVATE Threads::Threads)
    # The places of the script answered for a held ruler as for a player (played_places.h); the scan is Linux's.
    if(NOT WIN32)
        add_executable(test_played_places test/test_played_places.cpp)
        target_include_directories(test_played_places PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
        target_compile_options(test_played_places PRIVATE -O2 -Wall -Wextra)
        target_link_libraries(test_played_places PRIVATE Threads::Threads)
        add_test(NAME test_played_places COMMAND test_played_places)
    endif()
    # What a player's window shows before he starts a scheme (scheme_window.h).
    add_executable(test_scheme_window test/test_scheme_window.cpp)
    target_include_directories(test_scheme_window PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_scheme_window PRIVATE -O2 -Wall -Wextra)
    target_compile_definitions(test_scheme_window PRIVATE CK3_BRIDGE_DEBUG_VERBS)     # for the facts of a live test (test_facts.h)
    add_test(NAME test_scheme_window COMMAND test_scheme_window)
    add_executable(test_scheme_window_1_21_2 test/test_scheme_window.cpp)      # the same, for the tables of 1.21.2
    target_include_directories(test_scheme_window_1_21_2 PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_scheme_window_1_21_2 PRIVATE -O2 -Wall -Wextra)
    target_compile_definitions(test_scheme_window_1_21_2 PRIVATE CK3_BRIDGE_DEBUG_VERBS CK3_TARGET_1_21_2)
    add_test(NAME test_scheme_window_1_21_2 COMMAND test_scheme_window_1_21_2)
    # The veto table, the dispatch hook's decision, the attempt ring (ai_veto.h).
    add_executable(test_ai_veto test/test_ai_veto.cpp)
    target_include_directories(test_ai_veto PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_ai_veto PRIVATE -O2 -Wall -Wextra)
    # A title-history entry's date (zero-based month/day) and type (title_history.h).
    # create_title's de jure share by tier (dejure_bar.h); the control is the
    # superseded 51% rule and exits 0 only when exactly its marked rows disagree.
    foreach(_v test_dejure_bar test_dejure_bar_pre_fix_control)
        add_executable(${_v} test/test_dejure_bar.cpp)
        target_include_directories(${_v} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
        target_compile_options(${_v} PRIVATE -O2 -Wall -Wextra)
    endforeach()
    target_compile_definitions(test_dejure_bar_pre_fix_control PRIVATE DEJURE_BAR_PRE_FIX_CONTROL)
    # A faction's power threshold is told only when it read (faction_power.h)
    add_executable(test_faction_power test/test_faction_power.cpp)
    target_include_directories(test_faction_power PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_faction_power PRIVATE -O2 -Wall -Wextra)
    # Other rulers' armies where the disband check looks (armies_around.h)
    add_executable(test_armies_around test/test_armies_around.cpp)
    target_include_directories(test_armies_around PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_armies_around PRIVATE -O2 -Wall -Wextra)

    add_executable(test_title_history test/test_title_history.cpp)
    target_include_directories(test_title_history PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_title_history PRIVATE -O2 -Wall -Wextra)
    # The faction-demand letters, their refuse option, a dynamic option name (faction_demand.h).
    add_executable(test_quit_game test/test_quit_game.cpp)
    target_include_directories(test_quit_game PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_quit_game PRIVATE -O2 -Wall -Wextra)
    add_executable(test_faction_demand test/test_faction_demand.cpp)
    target_include_directories(test_faction_demand PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_faction_demand PRIVATE -O2 -Wall -Wextra)
    find_package(Threads REQUIRED)
    target_link_libraries(test_ai_veto PRIVATE Threads::Threads)
    # Unspent lifestyle points and the perk prerequisites check (lifestyle_points.h).
    add_executable(test_lifestyle_points test/test_lifestyle_points.cpp)
    target_include_directories(test_lifestyle_points PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_lifestyle_points PRIVATE -O2 -Wall -Wextra)
    # The monthly prestige/piety change from the game's cache (monthly_currency.h).
    add_executable(test_monthly_currency test/test_monthly_currency.cpp)
    target_include_directories(test_monthly_currency PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_monthly_currency PRIVATE -O2 -Wall -Wextra)
    # The sharing of a ruler's titles under a partition law, against recorded cases (partition_share.h)
    add_executable(test_partition_share test/test_partition_share.cpp)
    target_include_directories(test_partition_share PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include
                               ${CMAKE_CURRENT_SOURCE_DIR}/third_party)
    target_compile_options(test_partition_share PRIVATE -O2 -Wall -Wextra)
    # The line of succession with the holder's children first (heir_line.h)
    add_executable(test_heir_line test/test_heir_line.cpp)
    target_include_directories(test_heir_line PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_heir_line PRIVATE -O2 -Wall -Wextra)
    # An innovation's era is its place among the culture's eras (innovation_era.h)
    add_executable(test_innovation_era test/test_innovation_era.cpp)
    target_include_directories(test_innovation_era PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_innovation_era PRIVATE -O2 -Wall -Wextra)
    # A missing parent is no parent (family_ids.h)
    add_executable(test_family_ids test/test_family_ids.cpp)
    target_include_directories(test_family_ids PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_family_ids PRIVATE -O2 -Wall -Wextra)

    # Whom and which title an interaction's window offers (interaction_window.h).
    add_executable(test_interaction_window test/test_interaction_window.cpp)
    target_include_directories(test_interaction_window PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_interaction_window PRIVATE -O2 -Wall -Wextra)
    # A function-local `extern thread_local` inside an anonymous namespace named a
    # symbol nothing defines; the library linked, ctest passed, and CK3 refused to load it (undefined
    # symbol). The library must not import a non-weak bridge:: symbol.
    add_test(NAME test_no_undefined_bridge_symbols
             COMMAND sh -c "nm -D --undefined-only \"$<TARGET_FILE:ck3_bridge>\" | awk '$1 != \"w\"' | grep _ZN6bridge && exit 1 || exit 0")

    add_executable(test_cb_option_list test/test_cb_option_list.cpp)
    target_include_directories(test_cb_option_list PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    add_executable(test_offered_wars test/test_offered_wars.cpp)
    target_include_directories(test_offered_wars PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    add_executable(test_cb_price_file test/test_cb_price_file.cpp src/os/sha256.cpp)
    target_include_directories(test_cb_price_file PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_cb_price_file PRIVATE -O2 -Wall -Wextra)
    add_test(NAME test_cb_price_file COMMAND test_cb_price_file $ENV{CK3_GAME_DIR})
    foreach(_v test_script_templates test_script_templates_raw_control)
        add_executable(${_v} test/test_script_templates.cpp)
        target_include_directories(${_v} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
        target_compile_options(${_v} PRIVATE -O2 -Wall -Wextra)
    endforeach()
    target_compile_definitions(test_script_templates_raw_control PRIVATE SCRIPT_TPL_RAW_CONTROL)
    # The demo product's templates and switch (script_templates.h demo_*, demo_mode.h).
    foreach(_v test_demo_templates test_demo_templates_raw_control)
        add_executable(${_v} test/test_demo_templates.cpp)
        target_include_directories(${_v} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
        target_compile_options(${_v} PRIVATE -O2 -Wall -Wextra)
    endforeach()
    target_compile_definitions(test_demo_templates_raw_control PRIVATE DEMO_TPL_RAW_CONTROL)

    # CrashReporter inherited the listening socket and kept
    # it answering. The control is the superseded calls and must fail (WILL_FAIL).
    foreach(_v test_listener_fd test_listener_fd_legacy_control)
        add_executable(${_v} test/test_listener_fd.cpp src/listener_fd.cpp)
        target_include_directories(${_v} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
        target_compile_options(${_v} PRIVATE -O2 -Wall -Wextra)
    endforeach()
    target_compile_definitions(test_listener_fd_legacy_control PRIVATE CK3_LISTENER_LEGACY)

    # The game-day pause alarm's rule, engine-free.
    add_executable(test_pause_alarm test/test_pause_alarm.cpp src/pause_alarm.cpp)
    target_include_directories(test_pause_alarm PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets)
    target_link_libraries(test_pause_alarm PRIVATE Threads::Threads)
    target_compile_options(test_pause_alarm PRIVATE -O2 -Wall -Wextra)

    # query_war_stance's war scope and row rule on a fixture
    # from the 867 dump, through the real json_get_int; the prefix control is
    # the superseded scope read and must fail.
    foreach(_v test_war_scope test_war_scope_prefix_control)
        add_executable(${_v} test/test_war_scope.cpp src/json_helpers.cpp)
        target_include_directories(${_v} PRIVATE
            ${CMAKE_CURRENT_SOURCE_DIR}/include
            ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
            ${CMAKE_CURRENT_SOURCE_DIR}/third_party)
        target_link_libraries(${_v} PRIVATE Threads::Threads)
        target_compile_options(${_v} PRIVATE -O2 -Wall -Wextra)
    endforeach()
    target_compile_definitions(test_war_scope_prefix_control PRIVATE WAR_SCOPE_PREFIX_CONTROL)

    # The coordinator record a war_stance row reads
    # is its own side's, on a fixture from the 1097 dump; the prefix control is
    # the superseded last-record-wins map and must fail.
    foreach(_v test_war_stance_record test_war_stance_record_prefix_control)
        add_executable(${_v} test/test_war_stance_record.cpp)
        target_include_directories(${_v} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
        target_compile_options(${_v} PRIVATE -O2 -Wall -Wextra)
    endforeach()
    target_compile_definitions(test_war_stance_record_prefix_control PRIVATE WAR_STANCE_RECORD_PREFIX_CONTROL)

    # The failure-key pass runs only for a shown decision, and
    # the skip seeds are named by their hash; the prefix control is the superseded
    # "every failing block" rule and must fail.
    foreach(_v test_decision_eval_plan test_decision_eval_plan_prefix_control)
        add_executable(${_v} test/test_decision_eval_plan.cpp)
        target_include_directories(${_v} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
        target_compile_options(${_v} PRIVATE -O2 -Wall -Wextra)
    endforeach()
    target_compile_definitions(test_decision_eval_plan_prefix_control PRIVATE DECISION_EVAL_PLAN_PREFIX_CONTROL)

    # construct_building's optional location_id through
    # the real json_get_int; the prefix control is the superseded read and must fail.
    foreach(_v test_optional_id test_optional_id_prefix_control)
        add_executable(${_v} test/test_optional_id.cpp src/json_helpers.cpp)
        target_include_directories(${_v} PRIVATE
            ${CMAKE_CURRENT_SOURCE_DIR}/include
            ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
            ${CMAKE_CURRENT_SOURCE_DIR}/third_party)
        target_link_libraries(${_v} PRIVATE Threads::Threads)
        target_compile_options(${_v} PRIVATE -O2 -Wall -Wextra)
    endforeach()
    target_compile_definitions(test_optional_id_prefix_control PRIVATE OPTIONAL_ID_PREFIX_CONTROL)

    # The instance naming rules, compiled standalone. The test
    # is a CROSS-CHECK, not a second opinion: `scripts/test_multi_instance.py`
    # runs this binary and compares its answers, key for key, against the
    # python authority and the shell helper. Three transcriptions that agree
    # are a contract; three that drift are the bug this code removes.
    add_executable(test_instance_paths
        test/test_instance_paths.cpp
        src/instance_paths.cpp
    )
    target_include_directories(test_instance_paths PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(test_instance_paths PRIVATE -O2 -Wall -Wextra)

    # A ruler's direct vassals read from its vassal contracts.
    add_executable(test_vassal_roster
        test/test_vassal_roster.cpp
    )
    target_include_directories(test_vassal_roster PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
    )
    target_compile_options(test_vassal_roster PRIVATE -O2 -Wall -Wextra)

    # The bridge log's redaction of raw frames (log_redact.h,
    # header-only; RapidJSON decides whether a frame parses).
    add_executable(test_log_redact
        test/test_log_redact.cpp
    )
    target_include_directories(test_log_redact PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_compile_options(test_log_redact PRIVATE -O2 -Wall -Wextra)

    # CK3's real calendar (no twelve-30-day-month rendering).
    add_executable(test_game_date
        test/test_game_date.cpp
    )
    target_include_directories(test_game_date PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
    )
    target_compile_options(test_game_date PRIVATE -O2 -Wall -Wextra)

    # A siege's need, slowdown, blocker and days left (siege_view.h, header-only);
    # the control is the superseded read (the 0..20 "progress" of +0x1b0 judged at its cap) and
    # exits 0 only when exactly its marked rows disagree with the decompiled rule.
    foreach(_v test_siege_view test_siege_view_pre_fix_control)
        add_executable(${_v} test/test_siege_view.cpp)
        target_include_directories(${_v} PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
        target_compile_options(${_v} PRIVATE -O2 -Wall -Wextra)
    endforeach()
    target_compile_definitions(test_siege_view_pre_fix_control PRIVATE SIEGE_VIEW_PRE_FIX_CONTROL)

    # Which war a siege belongs to (siege_attribution.h, header-only).
    add_executable(test_siege_attribution
        test/test_siege_attribution.cpp
    )
    target_include_directories(test_siege_attribution PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(test_siege_attribution PRIVATE -O2 -Wall -Wextra)

    # A liege walk that cannot finish is 0, never the character's own id
    # (liege_walk.h, header-only; get_top_realm_ruler_id runs it on the game).
    # Realm county counts for many rulers from one walk (realm_tally.h,
    # header-only) against the per-ruler loop it replaced; the batch's id parser.
    add_executable(test_realm_tally
        test/test_realm_tally.cpp
    )
    target_include_directories(test_realm_tally PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_compile_options(test_realm_tally PRIVATE -O2 -Wall -Wextra)

    add_executable(test_liege_walk
        test/test_liege_walk.cpp
    )
    target_include_directories(test_liege_walk PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(test_liege_walk PRIVATE -O2 -Wall -Wextra)

    # The heir handoff's two decisions (played_line.h, header-only)
    # against the ONE case table the meter's Python mirror also answers to.
    add_executable(test_played_line
        test/test_played_line.cpp
    )
    target_include_directories(test_played_line PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_definitions(test_played_line PRIVATE
        PLAYED_LINE_VECTORS="${CMAKE_CURRENT_SOURCE_DIR}/../scripts/fixtures/played_line_vectors.tsv")
    target_compile_options(test_played_line PRIVATE -O2 -Wall -Wextra)

    # The played line followed per tick (line_watch.h, header-only).
    add_executable(test_line_watch
        test/test_line_watch.cpp
    )
    target_include_directories(test_line_watch PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(test_line_watch PRIVATE -O2 -Wall -Wextra)

    # A ping or broadcast never waits on a client that is not reading
    # (frame_send.h, header-only; a real socketpair).
    add_executable(test_frame_send
        test/test_frame_send.cpp
    )
    target_include_directories(test_frame_send PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(test_frame_send PRIVATE -O2 -Wall -Wextra)

    # A faction's war as the game reads it (faction_war.h).
    # HEADER-ONLY and engine-free: WAR_DB is a stand-in, so the rule (the whole
    # handle decides; the id given out is the war's own) is checked on a host.
    add_executable(test_faction_war
        test/test_faction_war.cpp
    )
    target_include_directories(test_faction_war PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(test_faction_war PRIVATE -O2 -Wall -Wextra)

    # An unreadable death date is not
    # "alive" (game_state.cpp's char_is_alive, compiled into the test).
    add_executable(test_char_is_alive
        test/test_char_is_alive.cpp
    )
    target_include_directories(test_char_is_alive PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
    )
    target_compile_options(test_char_is_alive PRIVATE -O2 -Wall -Wextra)

    # A game function declared `bool` is read by
    # its AL only (engine_bool.h). The control reads the same stubs the superseded way
    # (all 64 bits of RAX) and must fail.
    add_executable(test_engine_bool
        test/test_engine_bool.cpp
    )
    target_include_directories(test_engine_bool PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(test_engine_bool PRIVATE -O2 -Wall -Wextra)
    add_executable(test_engine_bool_prefix_control
        test/test_engine_bool.cpp
    )
    target_include_directories(test_engine_bool_prefix_control PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_definitions(test_engine_bool_prefix_control PRIVATE ENGINE_BOOL_PREFIX_CONTROL)
    target_compile_options(test_engine_bool_prefix_control PRIVATE -O2 -Wall -Wextra)

    # The typed speed read. HEADER-ONLY and engine-free, so the memory
    # fault that does not present as a legal "speed 1" is reachable host-side.
    add_executable(test_speed_read
        test/test_speed_read.cpp
    )
    target_include_directories(test_speed_read PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(test_speed_read PRIVATE -O2 -Wall -Wextra)

    # The speed write's ceiling (3, or the speed the episode declared)
    add_executable(test_speed_ceiling
        test/test_speed_ceiling.cpp
    )
    target_include_directories(test_speed_ceiling PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_definitions(test_speed_ceiling PRIVATE
        SPEED_CEILING_EVENT_HANDLER="${CMAKE_CURRENT_SOURCE_DIR}/src/event_handler.cpp")
    target_compile_options(test_speed_ceiling PRIVATE -O2 -Wall -Wextra)

    # The handler's OWN emission, on a host. `scripts/
    # acceptance_speed_fault.py` runs this to build its fixtures, so the wire
    # bytes the acceptance judges are the bridge's rather than a python model
    # of them. Built TWICE — the second with the superseded arithmetic restored,
    # as the acceptance's negative control.
    add_executable(speed_read_probe
        test/speed_read_probe.cpp
    )
    target_include_directories(speed_read_probe PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(speed_read_probe PRIVATE -O2 -Wall -Wextra)

    add_executable(speed_read_probe_prefix_control
        test/speed_read_probe.cpp
    )
    target_include_directories(speed_read_probe_prefix_control PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_definitions(speed_read_probe_prefix_control PRIVATE
        CK3_SPEED_PREFIX_CONTROL=1)
    target_compile_options(speed_read_probe_prefix_control PRIVATE -O2 -Wall -Wextra)

    # Leg (e). The strictness witness's fixtures come from the BRIDGE's
    # own code, not from a python model of it — and the negative control is the
    # SUPERSEDED rule compiled from the same source, so a control that stops
    # failing is a control whose premise the shipped code has adopted.
    add_executable(build_id_witness_probe
        test/build_id_witness_probe.cpp
        src/build_id_witness.cpp
    )
    target_include_directories(build_id_witness_probe PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(build_id_witness_probe PRIVATE -O2 -Wall -Wextra)

    add_executable(build_id_witness_probe_prefix_control
        test/build_id_witness_probe.cpp
        src/build_id_witness.cpp
    )
    target_include_directories(build_id_witness_probe_prefix_control PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_definitions(build_id_witness_probe_prefix_control PRIVATE
        CK3_WITNESS_PREFIX_CONTROL=1)
    target_compile_options(build_id_witness_probe_prefix_control PRIVATE -O2 -Wall -Wextra)

    # M1: session registry + ownership table.
    # session.cpp now takes the RESUME decision with world_identity's
    # judge_same_save() — one identity rule, not a second copy of it — so the
    # host target links world_identity.cpp and the engine-free TUs it needs.
    add_executable(test_session_registry
        test/test_session_registry.cpp
        ${SESSION_HOST_SOURCES}
    )

    # The cap-full row only exists with the roster FILLED, and a test
    # that does not fill it never runs the code it grades.
    add_executable(swap_character_probe
        test/swap_character_probe.cpp
        ${SESSION_HOST_SOURCES}
    )
    target_include_directories(swap_character_probe PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(swap_character_probe PRIVATE Threads::Threads)
    target_compile_options(swap_character_probe PRIVATE -O2 -Wall -Wextra)

    # Several rulers in one session — an ADDED claim keeps the
    # primary and counts against the cap. Registered with ctest below.
    add_executable(add_claim_probe
        test/add_claim_probe.cpp
        ${SESSION_HOST_SOURCES}
    )
    target_include_directories(add_claim_probe PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(add_claim_probe PRIVATE Threads::Threads)
    target_compile_options(add_claim_probe PRIVATE -O2 -Wall -Wextra)

    # The TLS guard/context offsets the bridge reads are the
    # ones AI_INTERACTION_CORE's own prologue uses (tls_prologue_scan.h), and
    # ck3_offsets.h agrees with them. Decodes real bytes with the bridge's Zydis.
    add_executable(tls_prologue_scan_probe test/tls_prologue_scan_probe.cpp)
    target_include_directories(tls_prologue_scan_probe PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
    )
    if(TARGET Zydis)
        target_link_libraries(tls_prologue_scan_probe PRIVATE Zydis)
    else()
        target_include_directories(tls_prologue_scan_probe PRIVATE ${ZYDIS_PREFIX}/include)
        target_link_libraries(tls_prologue_scan_probe PRIVATE
            ${ZYDIS_PREFIX}/lib64/libZydis.a ${ZYDIS_PREFIX}/lib64/libZycore.a)
    endif()
    target_compile_options(tls_prologue_scan_probe PRIVATE -O2 -Wall -Wextra)

    # construction_check's list arms the fake random scope
    # once per row; a row that trips the scope latch leaves the later rows unarmed.
    add_executable(latch_guarded_rows_probe test/latch_guarded_rows_probe.cpp)
    target_include_directories(latch_guarded_rows_probe PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_options(latch_guarded_rows_probe PRIVATE -O2 -Wall -Wextra)

    # The succession handoff at a full roster — the case that
    # spun check_controlled_handoff 2,574 times because claim-then-release cannot
    # work while the corpse still occupies the slot it needs.
    # The roster-divergence rollback must not destroy a real last_steered.
    # Same source set as handoff_swap_probe — the registry plus its host deps — since
    # the claim/release/undo sequence under test is entirely registry-level.
    # The claim pin must key on CLAIMS, not on being a control session.
    # Exercises claims_ever across claim, release and swap on the REAL registry, so
    # the "claimed then released" seat and the "never claimed" helper are separated
    # by the field rather than by a fixture's say-so. Same source set as
    # rollback_state_probe: the registry plus its host deps, no game.
    # Second pass: GRADE THE LEDGER'S REPORT. The first pass proved the
    # registry destroyed the non-participants while an episode could still seal invalid,
    # because unavailability's note_session_ended KEEPS the record accruing. Links the
    # REAL unavailability.cpp and reads snapshot() — the thing the bundle is built
    # from — so the discriminating pair is a pair of reports, not of registry states.
    add_executable(unavail_forget_probe
        test/unavail_forget_probe.cpp
        src/unavailability.cpp
    )
    target_include_directories(unavail_forget_probe PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_compile_options(unavail_forget_probe PRIVATE -O2 -Wall -Wextra)

    add_executable(claimless_detach_probe
        test/claimless_detach_probe.cpp
        ${SESSION_HOST_SOURCES}
    )
    target_include_directories(claimless_detach_probe PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(claimless_detach_probe PRIVATE Threads::Threads)
    target_compile_options(claimless_detach_probe PRIVATE -O2 -Wall -Wextra)

    add_executable(rollback_state_probe
        test/rollback_state_probe.cpp
        ${SESSION_HOST_SOURCES}
    )
    target_include_directories(rollback_state_probe PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(rollback_state_probe PRIVATE Threads::Threads)
    target_compile_options(rollback_state_probe PRIVATE -O2 -Wall -Wextra)

    # The aiwatch ring DROPS on full rather than overwriting, so a wrap
    # leaves no trace in the data and `dropped` is the only evidence. This probe
    # measures the real capacity (kSlots-1), the push at which loss begins, and
    # whether the loss is VISIBLE on a line of its own. Header-only: the watch is all
    # inline, so it needs no SESSION_HOST_SOURCES and links against nothing.
    add_executable(ai_watch_drop_probe
        test/ai_watch_drop_probe.cpp
    )
    target_include_directories(ai_watch_drop_probe PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_compile_options(ai_watch_drop_probe PRIVATE -O2 -Wall -Wextra)

    add_executable(handoff_swap_probe
        test/handoff_swap_probe.cpp
        ${SESSION_HOST_SOURCES}
    )
    target_include_directories(handoff_swap_probe PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(handoff_swap_probe PRIVATE Threads::Threads)
    target_compile_options(handoff_swap_probe PRIVATE -O2 -Wall -Wextra)
    target_include_directories(test_session_registry PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(test_session_registry PRIVATE Threads::Threads)
    target_compile_options(test_session_registry PRIVATE -O2 -Wall -Wextra)

    # The N=6 ownership ACCEPTANCE. Same real session.cpp as
    # test_session_registry, but it reports every check instead of aborting on
    # the first, and emits --json so scripts/acceptance_n6_ownership.py can
    # compare the elected primary and the roster bytes ACROSS FRESH PROCESSES —
    # the one determinism claim a single in-process run cannot make.
    add_executable(acceptance_n6_ownership
        test/acceptance_n6_ownership.cpp
        ${SESSION_HOST_SOURCES}
    )
    target_include_directories(acceptance_n6_ownership PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(acceptance_n6_ownership PRIVATE Threads::Threads)
    target_compile_options(acceptance_n6_ownership PRIVATE -O2 -Wall -Wextra)

    # IPC client-slot LIFECYCLE — release with an attached session,
    # double release, release racing a handshake, and the never-constructed
    # slot table that produced the production SIGSEGV. Links the real session
    # registry, so a leaked or double-destroyed session is observable.
    add_executable(test_client_slot
        test/test_client_slot.cpp
        src/client_slot.cpp
        ${SESSION_HOST_SOURCES}
    )
    target_include_directories(test_client_slot PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(test_client_slot PRIVATE Threads::Threads)
    target_compile_options(test_client_slot PRIVATE -O2 -Wall -Wextra)

    # NEGATIVE CONTROL. Identical source, built with the superseded guard
    # restored (-DCK3_SLOT_LEGACY_FD_GUARD). It MUST fail: the never-constructed
    # slot SIGSEGVs in the same statement as the production core, and the
    # handshake race orphans a session. Never run as part of a green suite —
    # it is the proof that the green suite is measuring something.
    add_executable(test_client_slot_negative_control
        test/test_client_slot.cpp
        src/client_slot.cpp
        ${SESSION_HOST_SOURCES}
    )
    target_include_directories(test_client_slot_negative_control PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_compile_definitions(test_client_slot_negative_control PRIVATE
        CK3_SLOT_LEGACY_FD_GUARD=1)
    target_link_libraries(test_client_slot_negative_control PRIVATE Threads::Threads)
    target_compile_options(test_client_slot_negative_control PRIVATE -O2 -Wall -Wextra)

    # Buffered, polarity-driven flush scheduler. Pure state
    # machine — no engine, no game, no stub globals needed.
    add_executable(test_flush_scheduler
        test/test_flush_scheduler.cpp
        src/flush_scheduler.cpp
    )
    target_include_directories(test_flush_scheduler PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_link_libraries(test_flush_scheduler PRIVATE Threads::Threads)
    target_compile_options(test_flush_scheduler PRIVATE -O2 -Wall -Wextra)

    # The params-fallback resolver. Engine-free by design so the
    # wire shapes a real client sends can be asserted on a host — the bug it
    # fixes was invisible to every existing test because they all framed their
    # arguments the one way the broken read happened to handle.
    # What the observer's meter read actually waits for. PURE —
    # wall time is passed in, so a whole episode's poll series runs in a
    # microsecond and no CK3 is needed.
    add_executable(meter_lane_latency_probe
        test/meter_lane_latency_probe.cpp
        src/flush_scheduler.cpp
    )
    target_include_directories(meter_lane_latency_probe PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_link_libraries(meter_lane_latency_probe PRIVATE Threads::Threads)
    target_compile_options(meter_lane_latency_probe PRIVATE -O2 -Wall -Wextra)

    add_executable(test_action_args
        test/test_action_args.cpp
        src/action_args.cpp
    )
    target_include_directories(test_action_args PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_compile_options(test_action_args PRIVATE -O2 -Wall -Wextra)

    # The diag record dtor the bridge calls is the one the engine's own
    # EVAL_WITH_FAILURES calls (engine bytes from the binary; header vs engine).
    add_executable(test_diag_dtor
        test/test_diag_dtor.cpp
    )
    target_include_directories(test_diag_dtor PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
    )
    target_compile_options(test_diag_dtor PRIVATE -O2 -Wall -Wextra)

    # The not_on_windows table refuses nothing against the Linux offsets.
    add_executable(test_win_anchor_refusal test/test_win_anchor_refusal.cpp)
    target_include_directories(test_win_anchor_refusal PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets)
    target_compile_options(test_win_anchor_refusal PRIVATE -O2 -Wall -Wextra)
    add_test(NAME test_win_anchor_refusal COMMAND test_win_anchor_refusal)

    # The console-handler ABI (console_call.h) under both std::string
    # layouts; the control lays the Windows argument out the superseded way and must
    # fail the MSVC rows.
    add_executable(test_console_call test/test_console_call.cpp)
    target_include_directories(test_console_call PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_console_call PRIVATE -O2 -Wall -Wextra)
    add_executable(test_console_call_prefix_control test/test_console_call.cpp)
    target_include_directories(test_console_call_prefix_control PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_console_call_prefix_control PRIVATE -O2 -Wall -Wextra)
    target_compile_definitions(test_console_call_prefix_control PRIVATE CK3_CONSOLE_CALL_PREFIX)

    # The decision-budget governor's ENFORCING half. Pure by
    # construction — no engine, no game, no stub global — because "is this agent
    # out of budget" must be provable without a running game. Also carries the
    # --replay mode scripts/test_budget_enforcement.py drives a recorded transcript
    # through, so there is exactly one implementation of the rule.
    add_executable(test_budget_ledger
        test/test_budget_ledger.cpp
        src/budget_ledger.cpp
    )
    target_include_directories(test_budget_ledger PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(test_budget_ledger PRIVATE Threads::Threads)
    target_compile_options(test_budget_ledger PRIVATE -O2 -Wall -Wextra)

    # The apply + ticket layer. Also engine-free — the plan is
    # applied against a FAKE FlushEffects, which is the whole point of the
    # scheduler/apply split.
    add_executable(test_pipeline
        test/test_pipeline.cpp
        src/flush_scheduler.cpp
        src/ticket_table.cpp
        src/flush_apply.cpp
    )
    target_include_directories(test_pipeline PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_link_libraries(test_pipeline PRIVATE Threads::Threads)
    target_compile_options(test_pipeline PRIVATE -O2 -Wall -Wextra)

    # The pipeline egress frame assembly. Header-only and pure, so
    # the splice that rewrites EVERY pipeline reply can be parsed and proved on
    # a host WITHOUT pulling the rest of the pipeline in — which is why this
    # target exists and is still the right shape for it.
    #
    # pipeline.cpp DOES link on a host: a host test
    # drives the real pipeline_note_episode_open and
    # reads the real pipeline_emit_state against 21 ordinary host TUs, the
    # generated dispatch-handler stubs test_release_handler already uses, and a
    # small engine boundary (bridge/test/clock_release_probe.cpp). An earlier
    # version of this comment said it could not, and that belief is WHY
    # clock release went unwitnessed through two tasks: nobody tried, because the
    # build file said not to. A build file states TARGETS; a comment in it states
    # a BELIEF, and a reassurance is no more a control than a warning is.
    add_executable(test_pipeline_frames test/test_pipeline_frames.cpp)
    target_include_directories(test_pipeline_frames PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_compile_options(test_pipeline_frames PRIVATE -O2 -Wall -Wextra)

    # NEGATIVE CONTROL. Same source with
    # -DCK3_PIPELINE_FRAME_UNTYPED=1: the frame closes with no `type`, as it
    # did before. It MUST fail — that untypeable frame is precisely what a
    # request_id-less client could neither route nor skip-list.
    add_executable(test_pipeline_frames_negative_control
        test/test_pipeline_frames.cpp)
    target_include_directories(test_pipeline_frames_negative_control PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_compile_definitions(test_pipeline_frames_negative_control PRIVATE
        CK3_PIPELINE_FRAME_UNTYPED=1)
    target_compile_options(test_pipeline_frames_negative_control PRIVATE
        -O2 -Wall -Wextra)

    # THE MODE POLICY TABLE. Pure — no engine, no globals,
    # no getenv — so the whole of what `null` MEANS is host-testable with no CK3
    # binary.
    #
    add_executable(test_pipeline_mode
        test/test_pipeline_mode.cpp
        src/pipeline_mode.cpp
        src/flush_scheduler.cpp
    )
    target_include_directories(test_pipeline_mode PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_compile_options(test_pipeline_mode PRIVATE -O2 -Wall -Wextra)

    # NEGATIVE CONTROL. Same two sources with
    # -DCK3_NULL_MODE_LEGACY_POLICY=1, which reverts the five predicates to the
    # policy the bridge ACTUALLY HAD without it: `pipeline_active()` was
    # `mode != Legacy`, and nothing consulted the mode about control sessions or
    # the checkpoint gate at all. It MUST fail. A test of a policy table would
    # otherwise pass by restating the table it is testing.
    add_executable(test_pipeline_mode_negative_control
        test/test_pipeline_mode.cpp
        src/pipeline_mode.cpp
        src/flush_scheduler.cpp
    )
    target_include_directories(test_pipeline_mode_negative_control PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_compile_definitions(test_pipeline_mode_negative_control PRIVATE
        CK3_NULL_MODE_LEGACY_POLICY=1)
    target_compile_options(test_pipeline_mode_negative_control PRIVATE
        -O2 -Wall -Wextra)

    # The drain correlation. Engine-free so the hand-off/settle
    # protocol can be driven on a host with no game — which is exactly where
    # the bug hid: the superseded correlation keyed on the client's OPTIONAL
    # request_id, and every existing test happened to send one.
    add_executable(test_drain_registry
        test/test_drain_registry.cpp
        src/drain_registry.cpp
    )
    target_include_directories(test_drain_registry PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(test_drain_registry PRIVATE Threads::Threads)
    target_compile_options(test_drain_registry PRIVATE -O2 -Wall -Wextra)

    # NEGATIVE CONTROL. Identical sources, built with
    # -DCK3_DRAIN_LEGACY_RID_KEY=1: the drain envelope loses its bridge-minted
    # ticket tag and correlation goes back to the client's optional, non-unique
    # request_id. It MUST fail — a rid-less call never settles and leaks its
    # payload, and two calls sharing one request_id collide. Never run as part
    # of a green suite; it is the proof that the green suite measures something.
    add_executable(test_drain_registry_negative_control
        test/test_drain_registry.cpp
        src/drain_registry.cpp
    )
    target_include_directories(test_drain_registry_negative_control PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_compile_definitions(test_drain_registry_negative_control PRIVATE
        CK3_DRAIN_LEGACY_RID_KEY=1)
    target_link_libraries(test_drain_registry_negative_control PRIVATE Threads::Threads)
    target_compile_options(test_drain_registry_negative_control PRIVATE -O2 -Wall -Wextra)

    # The pulse ledger. Engine-free — memory goes through an
    # abstract PulseMemory, so the crash path is reproduced with a real
    # siglongjmp and no CK3 binary.
    add_executable(test_pulse_ledger
        test/test_pulse_ledger.cpp
        src/pulse_ledger.cpp
    )
    target_include_directories(test_pulse_ledger PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_link_libraries(test_pulse_ledger PRIVATE Threads::Threads)
    target_compile_options(test_pulse_ledger PRIVATE -O2 -Wall -Wextra)

    # release_character's HANDLER ORDERING.
    #
    # The bug was a composition: two individually-correct guards in the wrong
    # order inside do_release_character, so every release of a session-owned
    # character answered not_in_roster AFTER having already dropped the claim,
    # and skipped the cleanup half (personality lock, council lock, native AI).
    # test_session_registry could not see it — it drives SessionRegistry
    # directly, and the registry half is correct. So this test links the REAL
    # dispatch_router.cpp and calls the real handler.
    #
    # dispatch_router.cpp also carries the master dispatch table, which names
    # ~150 handlers that live in other (engine-bound) TUs. They are supplied as
    # WEAK no-ops generated from the header; the handlers dispatch_router.cpp
    # defines itself provide strong definitions and win the link.
    find_program(CK3_PYTHON3 NAMES python3 REQUIRED)
    set(DISPATCH_HANDLER_STUBS ${CMAKE_CURRENT_BINARY_DIR}/dispatch_handler_stubs.cpp)
    add_custom_command(
        OUTPUT ${DISPATCH_HANDLER_STUBS}
        COMMAND ${CK3_PYTHON3}
                ${CMAKE_CURRENT_SOURCE_DIR}/test/gen_dispatch_handler_stubs.py
                ${CMAKE_CURRENT_SOURCE_DIR}/include/action_dispatch_internal.h
                ${DISPATCH_HANDLER_STUBS}
        DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/test/gen_dispatch_handler_stubs.py
                ${CMAKE_CURRENT_SOURCE_DIR}/include/action_dispatch_internal.h
        COMMENT "Generating weak dispatch-handler stubs for test_release_handler"
        VERBATIM
    )

    set(RELEASE_HANDLER_SOURCES
        test/test_release_handler.cpp
        src/dispatch_router.cpp
        ${SESSION_HOST_SOURCES}
        src/json_helpers.cpp
        src/budget_ledger.cpp
        src/instance_paths.cpp
        # dispatch_router.cpp's observe-mode gate asks the mode
        # policy whether a null-mode observer may issue a clock verb, so it
        # needs pipeline_mode()/mode_admits_observer_clock_verbs() at link time.
        # ANY host target that compiles dispatch_router.cpp needs this TU — see
        # the note beside src/pipeline_mode.cpp in the library list above.
        src/pipeline_mode.cpp
        # dispatch_router.cpp's get_bridge_state reports the deferred
        # coordinator's two refusal counts, so this target needs their leaf TU
        # at link time — the same rule, one symbol later.
        src/deferred_counters.cpp
        # dispatch_router.cpp's clock verbs clear the game-day pause alarm.
        src/pause_alarm.cpp
        # get_controlled_character and the dispatch scope ask it.
        src/actor_resolve.cpp
        ${DISPATCH_HANDLER_STUBS}
    )
    set(RELEASE_HANDLER_INCLUDES
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )

    add_executable(test_release_handler ${RELEASE_HANDLER_SOURCES})
    target_include_directories(test_release_handler PRIVATE ${RELEASE_HANDLER_INCLUDES})
    target_link_libraries(test_release_handler PRIVATE Threads::Threads)
    target_compile_options(test_release_handler PRIVATE -O2 -Wall -Wextra)

    # NEGATIVE CONTROL. Identical source, with dispatch_router.cpp built
    # -DCK3_RELEASE_LEGACY_ORDER: the ownership release goes back above the
    # roster guard, and set_controlled_character's AI-disable goes back above
    # its own roster check. It MUST fail, reproducing the live 2026-09-10
    # symptom verbatim ({"success":false,"reason":"not_in_roster"} on a claim
    # that has in fact already been released). Never run as part of a green
    # suite — it is the proof that the green suite measures something.
    add_executable(test_release_handler_negative_control ${RELEASE_HANDLER_SOURCES})
    target_include_directories(test_release_handler_negative_control PRIVATE
        ${RELEASE_HANDLER_INCLUDES})
    target_compile_definitions(test_release_handler_negative_control PRIVATE
        CK3_RELEASE_LEGACY_ORDER=1)
    target_link_libraries(test_release_handler_negative_control PRIVATE Threads::Threads)
    target_compile_options(test_release_handler_negative_control PRIVATE -O2 -Wall -Wextra)

    # The debug verbs are compiled out and answer unavailable_in_release.
    # Same sources as test_release_handler (the REAL dispatch_router.cpp). The
    # negative control builds it with CK3_BRIDGE_DEBUG_VERBS and MUST fail.
    set(DEBUG_VERBS_SOURCES ${RELEASE_HANDLER_SOURCES})
    list(REMOVE_ITEM DEBUG_VERBS_SOURCES test/test_release_handler.cpp)
    list(APPEND DEBUG_VERBS_SOURCES test/test_debug_verbs.cpp)
    add_executable(test_debug_verbs ${DEBUG_VERBS_SOURCES})
    target_include_directories(test_debug_verbs PRIVATE ${RELEASE_HANDLER_INCLUDES})
    target_link_libraries(test_debug_verbs PRIVATE Threads::Threads)
    target_compile_options(test_debug_verbs PRIVATE -O2 -Wall -Wextra)
    add_executable(test_debug_verbs_negative_control ${DEBUG_VERBS_SOURCES})
    target_include_directories(test_debug_verbs_negative_control PRIVATE
        ${RELEASE_HANDLER_INCLUDES})
    target_compile_definitions(test_debug_verbs_negative_control PRIVATE
        CK3_BRIDGE_DEBUG_VERBS)
    target_link_libraries(test_debug_verbs_negative_control PRIVATE Threads::Threads)
    target_compile_options(test_debug_verbs_negative_control PRIVATE -O2 -Wall -Wextra)

    # An unnamed actor resolves by ONE rule (actor_resolve.h): the
    # pure table, and the same rule through the REAL dispatch_action of the REAL
    # dispatch_router.cpp (strong test handlers stand in for the engine-bound
    # ones). The negative control builds actor_resolve.cpp -DCK3_ACTOR_PRE_FIX
    # (every call keeps its handler's historical chain, the superseded tree's
    # behaviour) and exits 0 only when EXACTLY its named rows fail.
    set(ACTOR_RESOLVE_SOURCES ${RELEASE_HANDLER_SOURCES})
    list(REMOVE_ITEM ACTOR_RESOLVE_SOURCES test/test_release_handler.cpp src/actor_resolve.cpp)
    add_executable(test_actor_resolve ${ACTOR_RESOLVE_SOURCES}
                   test/test_actor_resolve.cpp src/actor_resolve.cpp)
    target_include_directories(test_actor_resolve PRIVATE ${RELEASE_HANDLER_INCLUDES})
    target_link_libraries(test_actor_resolve PRIVATE Threads::Threads)
    target_compile_options(test_actor_resolve PRIVATE -O2 -Wall -Wextra)
    add_library(actor_resolve_pre_fix OBJECT src/actor_resolve.cpp)
    target_include_directories(actor_resolve_pre_fix PRIVATE ${RELEASE_HANDLER_INCLUDES})
    target_compile_definitions(actor_resolve_pre_fix PRIVATE CK3_ACTOR_PRE_FIX=1)
    add_executable(test_actor_resolve_pre_fix_control ${ACTOR_RESOLVE_SOURCES}
                   test/test_actor_resolve.cpp $<TARGET_OBJECTS:actor_resolve_pre_fix>)
    target_include_directories(test_actor_resolve_pre_fix_control PRIVATE ${RELEASE_HANDLER_INCLUDES})
    target_compile_definitions(test_actor_resolve_pre_fix_control PRIVATE CK3_ACTOR_PRE_FIX_CONTROL=1)
    target_link_libraries(test_actor_resolve_pre_fix_control PRIVATE Threads::Threads)
    target_compile_options(test_actor_resolve_pre_fix_control PRIVATE -O2 -Wall -Wextra)
    add_test(NAME test_actor_resolve COMMAND test_actor_resolve)
    add_test(NAME test_actor_resolve_pre_fix_control COMMAND test_actor_resolve_pre_fix_control)

    # A read that faulted on an inline path is answered (memory_access_fault,
    # or degraded), never a silent 0. Same sources as test_release_handler (the
    # REAL dispatch_router.cpp) against a synthetic image whose PLAYER_CHAR_ID
    # page is PROT_NONE. ff4 P1: plus the REAL personality.cpp (set_ai_personality:
    # a fault before its store refuses, one after it is said); the test supplies
    # its three engine-bound neighbours (install_hook, the pipeline's episode-open
    # note, the reader's world reconcile).
    set(FAULT_REPLY_SOURCES ${RELEASE_HANDLER_SOURCES})
    list(REMOVE_ITEM FAULT_REPLY_SOURCES test/test_release_handler.cpp)
    list(APPEND FAULT_REPLY_SOURCES test/test_fault_reply.cpp src/personality.cpp)
    add_executable(test_fault_reply ${FAULT_REPLY_SOURCES})
    target_include_directories(test_fault_reply PRIVATE ${RELEASE_HANDLER_INCLUDES})
    target_link_libraries(test_fault_reply PRIVATE Threads::Threads)
    target_compile_options(test_fault_reply PRIVATE -O2 -Wall -Wextra)

    # A name-cache MISS is answered as PENDING (`name_key` +
    # `name_pending: true`, no `name`), never with the localization key
    # presented as the name. Same sources as test_release_handler (the REAL
    # dispatch_router.cpp) plus the REAL name_tables.cpp: the engine resolver
    # is the documented test seam set_character_name_resolver(). The negative
    # control builds dispatch_router.cpp with CK3_NAME_LEGACY_KEY_FALLBACK (the
    # superseded reader) and MUST fail on the first-read assertions.
    set(NAME_PENDING_SOURCES ${RELEASE_HANDLER_SOURCES})
    list(REMOVE_ITEM NAME_PENDING_SOURCES test/test_release_handler.cpp)
    list(APPEND NAME_PENDING_SOURCES test/name_pending_probe.cpp src/name_tables.cpp)
    add_executable(name_pending_probe ${NAME_PENDING_SOURCES})
    target_include_directories(name_pending_probe PRIVATE ${RELEASE_HANDLER_INCLUDES})
    target_link_libraries(name_pending_probe PRIVATE Threads::Threads)
    target_compile_options(name_pending_probe PRIVATE -O2 -Wall -Wextra)
    add_executable(name_pending_probe_negative_control ${NAME_PENDING_SOURCES})
    target_include_directories(name_pending_probe_negative_control PRIVATE
        ${RELEASE_HANDLER_INCLUDES})
    target_compile_definitions(name_pending_probe_negative_control PRIVATE
        CK3_NAME_LEGACY_KEY_FALLBACK=1)
    target_link_libraries(name_pending_probe_negative_control PRIVATE Threads::Threads)
    target_compile_options(name_pending_probe_negative_control PRIVATE -O2 -Wall -Wextra)

    # The REAL ipc_server.cpp on a real socket — the peer-uid
    # check is wired at accept(), the reader caps line length and nesting.
    # Inherits ck3_bridge's compile definitions, so it parses with the
    # library's RapidJSON default flags.
    get_target_property(_ck3_bridge_defs ck3_bridge COMPILE_DEFINITIONS)
    add_executable(test_ipc_wiring
        test/test_ipc_wiring.cpp
        src/ipc_server.cpp
        src/listener_fd.cpp
        ${SESSION_HOST_SOURCES}
        src/instance_paths.cpp
        src/pipeline_mode.cpp
        src/json_helpers.cpp
        src/client_slot.cpp
        src/log_archive.cpp
        src/build_id_witness.cpp
    )
    add_dependencies(test_ipc_wiring gen_provenance)
    target_include_directories(test_ipc_wiring PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
        ${CMAKE_CURRENT_BINARY_DIR}
    )
    if(_ck3_bridge_defs)
        target_compile_definitions(test_ipc_wiring PRIVATE ${_ck3_bridge_defs})
    endif()
    target_link_libraries(test_ipc_wiring PRIVATE Threads::Threads)
    target_compile_options(test_ipc_wiring PRIVATE -O2 -Wall -Wextra)

    # The SLOW REQUEST line's host PSI figures.
    if(NOT WIN32)
        add_executable(test_host_pressure test/test_host_pressure.cpp)
        target_include_directories(test_host_pressure PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
        target_compile_options(test_host_pressure PRIVATE -O2 -Wall -Wextra)
        add_test(NAME test_host_pressure COMMAND test_host_pressure)
    endif()

    # The REAL IntentQueue — a reader never finds an
    # intent in neither the live queue nor the completed ring.
    add_executable(test_intent_lookup
        test/test_intent_lookup.cpp
        src/intent_queue.cpp
    )
    target_include_directories(test_intent_lookup PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(test_intent_lookup PRIVATE Threads::Threads)
    target_compile_options(test_intent_lookup PRIVATE -O2 -Wall -Wextra)
    # The same test under ThreadSanitizer and
    # AddressSanitizer (GCC/Clang on Linux). A race or a use-after-free the
    # sanitizer reports exits non-zero, so the ctest row reds. A toolchain
    # without the sanitizer runtime (libtsan / libasan not installed) gets the
    # row as SKIPPED (exit 77): "could not look", never a pass.
    if(NOT WIN32 AND CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
        include(CheckCXXSourceCompiles)
        foreach(_san thread address)
            set(_t test_intent_lookup_${_san})
            set(CMAKE_REQUIRED_FLAGS "-fsanitize=${_san}")
            set(CMAKE_REQUIRED_LINK_OPTIONS "-fsanitize=${_san}")
            check_cxx_source_compiles("int main(){return 0;}" CK3_HAVE_SANITIZER_${_san})
            unset(CMAKE_REQUIRED_FLAGS)
            unset(CMAKE_REQUIRED_LINK_OPTIONS)
            if(CK3_HAVE_SANITIZER_${_san})
                add_executable(${_t} test/test_intent_lookup.cpp src/intent_queue.cpp)
                target_include_directories(${_t} PRIVATE
                    ${CMAKE_CURRENT_SOURCE_DIR}/include
                    ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
                    ${CMAKE_CURRENT_SOURCE_DIR}/third_party
                )
                target_link_libraries(${_t} PRIVATE Threads::Threads -fsanitize=${_san})
                target_compile_options(${_t} PRIVATE -O1 -g -fno-omit-frame-pointer
                                       -fsanitize=${_san} -Wall -Wextra)
                add_test(NAME ${_t} COMMAND ${_t})
            else()
                add_test(NAME ${_t} COMMAND sh -c
                         "echo 'SKIPPED: -fsanitize=${_san} does not link (no runtime installed)'; exit 77")
            endif()
            set_tests_properties(${_t} PROPERTIES SKIP_RETURN_CODE 77)
        endforeach()
        set_property(TEST test_intent_lookup_thread APPEND PROPERTY
            ENVIRONMENT "TSAN_OPTIONS=halt_on_error=1:exitcode=66:second_deadlock_stack=1")
        set_property(TEST test_intent_lookup_address APPEND PROPERTY
            ENVIRONMENT "ASAN_OPTIONS=halt_on_error=1:detect_leaks=0")
    endif()

    # D2: the REAL reader serves a game-state read through the
    # game-thread drain (run_on_game_thread / run_game_thread_jobs) with the
    # same bytes paused or running, times out typed with no drain, and the
    # bridge goes ACTIVE on the first drain without a tick.
    add_executable(test_game_thread_reads
        test/test_game_thread_reads.cpp
        src/ipc_server.cpp
        src/listener_fd.cpp
        ${SESSION_HOST_SOURCES}
        src/instance_paths.cpp
        src/pipeline_mode.cpp
        src/json_helpers.cpp
        src/client_slot.cpp
        src/log_archive.cpp
        src/build_id_witness.cpp
    )
    add_dependencies(test_game_thread_reads gen_provenance)
    target_include_directories(test_game_thread_reads PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
        ${CMAKE_CURRENT_BINARY_DIR}
    )
    if(_ck3_bridge_defs)
        target_compile_definitions(test_game_thread_reads PRIVATE ${_ck3_bridge_defs})
    endif()
    target_link_libraries(test_game_thread_reads PRIVATE Threads::Threads)
    target_compile_options(test_game_thread_reads PRIVATE -O2 -Wall -Wextra)

    # The REAL reader serves one line per client per round,
    # so a Tier-1 get_tick_info is not held behind another client's burst of
    # game-thread reads (the seated-run meter timeouts).
    add_executable(test_reader_fairness
        test/test_reader_fairness.cpp
        src/ipc_server.cpp
        src/listener_fd.cpp
        ${SESSION_HOST_SOURCES}
        src/instance_paths.cpp
        src/pipeline_mode.cpp
        src/json_helpers.cpp
        src/client_slot.cpp
        src/log_archive.cpp
        src/build_id_witness.cpp
    )
    add_dependencies(test_reader_fairness gen_provenance)
    target_include_directories(test_reader_fairness PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
        ${CMAKE_CURRENT_BINARY_DIR}
    )
    if(_ck3_bridge_defs)
        target_compile_definitions(test_reader_fairness PRIVATE ${_ck3_bridge_defs})
    endif()
    target_link_libraries(test_reader_fairness PRIVATE Threads::Threads)
    target_compile_options(test_reader_fairness PRIVATE -O2 -Wall -Wextra)

    # The succession handoff never binds the human player.
    add_executable(test_handoff_player
        test/test_handoff_player.cpp
        ${SESSION_HOST_SOURCES}
    )
    target_include_directories(test_handoff_player PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(test_handoff_player PRIVATE Threads::Threads)
    target_compile_options(test_handoff_player PRIVATE -O2 -Wall -Wextra)

    # Unavailability accounting + the episode
    # policy. Pure, no engine deps, no CK3 binary.
    add_executable(test_unavailability
        test/test_unavailability.cpp
        src/unavailability.cpp
        src/episode_policy.cpp
    )
    target_include_directories(test_unavailability PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        # exclusion_rule.h computes the horizon span through
        # ck3::game_date (the ENGINE's calendar), which lives beside
        # the offsets header. Still engine-FREE: constants only, no reads.
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
    )
    target_link_libraries(test_unavailability PRIVATE Threads::Threads)
    target_compile_options(test_unavailability PRIVATE -O2 -Wall -Wextra)
    # ACCEPTANCE: X is a RULE (5% of the DECLARED horizon), not the
    # constant 365. Two targets from ONE source, the speed_read_probe
    # pattern: the product lane links the shipped modules; the NEGATIVE CONTROL
    # links the REAL superseded bytes pulled out of git history into
    # scripts/fixtures/exclusion_rule/superseded/, and must FAIL the probe's lanes B and D.
    # Real bytes rather than a re-implementation, because a control that
    # re-implements the hazard proves only that the re-implementation is wrong.
    # Driven by scripts/acceptance_exclusion_fraction.py.
    add_executable(acceptance_exclusion_fraction
        test/acceptance_exclusion_fraction.cpp
        src/unavailability.cpp
        src/episode_policy.cpp
    )
    target_include_directories(acceptance_exclusion_fraction PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
    )
    target_link_libraries(acceptance_exclusion_fraction PRIVATE Threads::Threads)
    target_compile_options(acceptance_exclusion_fraction PRIVATE -O2 -Wall -Wextra)

if(EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/../scripts/fixtures/exclusion_rule/superseded)
    set(EXCLUSION_PREFIX_DIR
        ${CMAKE_CURRENT_SOURCE_DIR}/../scripts/fixtures/exclusion_rule/superseded)
    add_executable(acceptance_exclusion_fraction_negative_control
        test/acceptance_exclusion_fraction.cpp
        ${EXCLUSION_PREFIX_DIR}/unavailability.cpp
        ${EXCLUSION_PREFIX_DIR}/episode_policy.cpp
    )
    # THE FIXTURE DIRECTORY COMES FIRST so the superseded .cpp files resolve their
    # own superseded headers, never the shipped ones beside them.
    target_include_directories(acceptance_exclusion_fraction_negative_control
        BEFORE PRIVATE ${EXCLUSION_PREFIX_DIR})
    target_compile_definitions(acceptance_exclusion_fraction_negative_control
        PRIVATE CK3_EXCLUSION_PREFIX_CONTROL=1)
    target_link_libraries(acceptance_exclusion_fraction_negative_control
        PRIVATE Threads::Threads)
    target_compile_options(acceptance_exclusion_fraction_negative_control
        PRIVATE -O2 -Wall -Wextra)
else()
    message(STATUS "fixture dir absent; skipping acceptance_exclusion_fraction_negative_control")
endif()

    # THE RESTING SPEED IS THE DECLARED PIN. The flush planner's
    # restore step is the SECOND writer of the game speed — it reaches
    # game_set_speed through the effects vtable, so a grep for the function name
    # finds one call site while two paths write, and it logs no "Action:
    # set_speed" line. Both TUs are engine-free, so the question "what speed does
    # the plan's SetSpeed step carry?" is answerable on a host with no CK3.
    add_executable(acceptance_resting_speed
        test/acceptance_resting_speed.cpp
        src/flush_scheduler.cpp
        src/episode_policy.cpp
    )
    target_include_directories(acceptance_resting_speed PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
    )
    target_link_libraries(acceptance_resting_speed PRIVATE Threads::Threads)
    target_compile_options(acceptance_resting_speed PRIVATE -O2 -Wall -Wextra)

    # THE NEGATIVE CONTROL: the same probe over the SUPERSEDED BYTES, pinned by
    # blob SHA in scripts/fixtures/resting_speed/superseded/. It must FAIL —
    # the planner rests at a hard-coded 3 there, whatever the episode declares.
if(EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/../scripts/fixtures/resting_speed/superseded)
    set(RESTING_SPEED_PREFIX_DIR
        ${CMAKE_CURRENT_SOURCE_DIR}/../scripts/fixtures/resting_speed/superseded)
    add_executable(acceptance_resting_speed_negative_control
        test/acceptance_resting_speed.cpp
        ${RESTING_SPEED_PREFIX_DIR}/flush_scheduler.cpp
        ${RESTING_SPEED_PREFIX_DIR}/episode_policy.cpp
    )
    # THE FIXTURE DIRECTORY COMES FIRST so the superseded .cpp files resolve their
    # own superseded headers, never the shipped ones beside them.
    target_include_directories(acceptance_resting_speed_negative_control
        BEFORE PRIVATE ${RESTING_SPEED_PREFIX_DIR})
    target_include_directories(acceptance_resting_speed_negative_control PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets)
    target_compile_definitions(acceptance_resting_speed_negative_control
        PRIVATE CK3_RESTING_SPEED_PREFIX_CONTROL=1)
    target_link_libraries(acceptance_resting_speed_negative_control
        PRIVATE Threads::Threads)
    target_compile_options(acceptance_resting_speed_negative_control
        PRIVATE -O2 -Wall -Wextra)
else()
    message(STATUS "fixture dir absent; skipping acceptance_resting_speed_negative_control")
endif()

    # The ended-war ledger and the war-IDENTITY rule. war_history.cpp
    # is engine-free by construction (no offsets header, no globals), so the
    # rule that keeps the two 1066 k_england wars apart is testable with no
    # CK3 process at all.
    add_executable(test_war_history
        test/test_war_history.cpp
        src/war_history.cpp
    )
    target_include_directories(test_war_history PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_link_libraries(test_war_history PRIVATE Threads::Threads)
    target_compile_options(test_war_history PRIVATE -O2 -Wall -Wextra)

    # The action log's verdict/poll fields and the drain's outcome row
    # (include/action_log_row.h, header-only); the wiring half reads the
    # product sources, comment-stripped, from the source dir it is given.
    add_executable(test_action_log_row test/test_action_log_row.cpp)
    target_include_directories(test_action_log_row PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_compile_options(test_action_log_row PRIVATE -O2 -Wall -Wextra)

    # When a claim may carry a claim war (include/claim_rule.h);
    # the wiring half reads the product sources, comment-stripped.
    add_executable(test_claim_rule test/test_claim_rule.cpp)
    target_include_directories(test_claim_rule PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_claim_rule PRIVATE -O2 -Wall -Wextra)

    # One holder read for a council seat (include/council_holder.h), called by
    # query_council and appoint_councillor; the wiring half reads the product sources, comment-stripped.
    add_executable(test_council_holder test/test_council_holder.cpp)
    target_include_directories(test_council_holder PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_council_holder PRIVATE -O2 -Wall -Wextra)

    # The whole id a game function compares (include/engine_id.h): the decision, a census of
    # masked ids handed to commands (with a control that runs), and the five call sites.
    add_executable(test_engine_id test/test_engine_id.cpp)
    target_include_directories(test_engine_id PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/include)
    target_compile_options(test_engine_id PRIVATE -O2 -Wall -Wextra)

    # World-reload detection + world-scoped cache invalidation.
    # Compiles world_epoch.cpp and name_tables.cpp standalone; the engine name
    # resolver is replaced through set_character_name_resolver().
    add_executable(test_world_epoch
        test/test_world_epoch.cpp
        src/world_epoch.cpp
        src/name_tables.cpp
    )
    target_include_directories(test_world_epoch PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(test_world_epoch PRIVATE Threads::Threads)
    target_compile_options(test_world_epoch PRIVATE -O2 -Wall -Wextra)

    # ACCEPTANCE: a save reload drops every world-scoped cache. Links the
    # REAL world_epoch.cpp / name_tables.cpp / war_history.cpp /
    # personality_world_reset.cpp. Driven by scripts/acceptance_world_reset.py,
    # which adds the structural lane for the three caches that live inside
    # engine-coupled TUs and cannot be linked on a host.
    add_executable(acceptance_world_reset
        test/acceptance_world_reset.cpp
        src/world_epoch.cpp
        src/name_tables.cpp
        src/war_history.cpp
        src/personality_world_reset.cpp
    )
    target_include_directories(acceptance_world_reset PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(acceptance_world_reset PRIVATE Threads::Threads)
    target_compile_options(acceptance_world_reset PRIVATE -O2 -Wall -Wextra)

    # ACCEPTANCE: quarantined agent steering is restored ONLY when the
    # loaded world is PROVABLY the same save. Links the REAL world_identity.cpp,
    # personality_world_reset.cpp, personality_persist.cpp and world_epoch.cpp —
    # every one engine-free — so the negative control ("a DIFFERENT save must not
    # restore") runs with no CK3 binary. Driven by
    # scripts/acceptance_save_identity.py, which adds the structural lane.
    add_executable(acceptance_save_identity
        test/acceptance_save_identity.cpp
        src/world_epoch.cpp
        src/world_identity.cpp
        src/episode_policy.cpp
        src/action_args.cpp
        src/personality_world_reset.cpp
        src/personality_persist.cpp
    )
    target_include_directories(acceptance_save_identity PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(acceptance_save_identity PRIVATE Threads::Threads)
    target_compile_options(acceptance_save_identity PRIVATE -O2 -Wall -Wextra)

    # The .init_array CONTRACT, asserted against the BUILT .so —
    # every C++ dynamic initializer runs BEFORE dll_init(). dll_init starts
    # threads (reader/server/conductor/game-ready poller) and writes globals
    # synchronously; without init_priority(101) all of that ran against raw
    # .bss. Reads the .so as a FILE — it must never dlopen it, which would run
    # dll_init here. Depends on the library so it always tests a fresh build.
    add_executable(test_init_order
        test/test_init_order.cpp
    )
    target_include_directories(test_init_order PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
    )
    target_compile_definitions(test_init_order PRIVATE
        CK3_BRIDGE_SO_PATH="$<TARGET_FILE:ck3_bridge>")
    target_compile_options(test_init_order PRIVATE -O2 -Wall -Wextra)
    add_dependencies(test_init_order ck3_bridge)
    # ACCEPTANCE (R7c/R2a): a session survives a socket drop, resumes
    # with its claims INTACT, gets its steering back on the same save and NOT on
    # a different one, and the unavailability span for the gap is RECORDED, not
    # reset. Links the REAL session.cpp, the REAL world_identity.cpp and the REAL
    # unavailability.cpp/episode_policy.cpp — so the whole chain that decides an
    # episode's validity is exercised with no CK3 binary. Driven by
    # scripts/acceptance_session_resume.py.
    set(RESUME_ACCEPTANCE_SOURCES
        test/acceptance_session_resume.cpp
        ${SESSION_HOST_SOURCES}
        src/unavailability.cpp
    )
    add_executable(acceptance_session_resume ${RESUME_ACCEPTANCE_SOURCES})
    target_include_directories(acceptance_session_resume PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(acceptance_session_resume PRIVATE Threads::Threads)
    target_compile_options(acceptance_session_resume PRIVATE -O2 -Wall -Wextra)

    # THE NEGATIVE CONTROL. Identical source, one macro: the resume identity
    # clause always allows. The symptom comes straight back — a session
    # keeps claims (and therefore steering) over characters in a world it never
    # saw — and this binary MUST FAIL. An acceptance that cannot fail is not
    # evidence.
    add_executable(acceptance_session_resume_negative_control ${RESUME_ACCEPTANCE_SOURCES})
    target_include_directories(acceptance_session_resume_negative_control PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(acceptance_session_resume_negative_control PRIVATE Threads::Threads)
    target_compile_options(acceptance_session_resume_negative_control PRIVATE
        -O2 -Wall -Wextra -DCK3_RESUME_NO_IDENTITY_CHECK)

    # THE SECOND NEGATIVE CONTROL. Identical source, one macro: the
    # detach report counts EVERY non-attached session — what it did before this
    # task — so a dropped OBSERVE session publishes state/detached-since and the
    # abort ladder aborts a healthy arm episode reason=session_lost because an
    # observer blinked. This binary MUST FAIL, and must fail on the OBSERVER
    # lane specifically: a control that fails to COMPILE is a control doing
    # nothing.
    add_executable(acceptance_session_resume_observer_negative_control
        ${RESUME_ACCEPTANCE_SOURCES})
    target_include_directories(acceptance_session_resume_observer_negative_control PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/include
        ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
        ${CMAKE_CURRENT_SOURCE_DIR}/third_party
    )
    target_link_libraries(acceptance_session_resume_observer_negative_control
        PRIVATE Threads::Threads)
    target_compile_options(acceptance_session_resume_observer_negative_control PRIVATE
        -O2 -Wall -Wextra -DCK3_DETACH_REPORT_COUNTS_OBSERVERS)

    # Grep gate: every world-scoped cache clear function must have a real
    # caller. The original bug was clear_name_cache() existing with ZERO callers.
    # Runs on every build of the test targets; a regression fails the build.
    add_custom_target(bridge_cache_invalidation_gate ALL
        COMMAND ${CMAKE_COMMAND} -E env bash
                ${CMAKE_CURRENT_SOURCE_DIR}/test/gate_cache_invalidation.sh
                ${CMAKE_CURRENT_SOURCE_DIR}
        COMMENT "Gate: world-scoped cache clears have callers"
        VERBATIM
    )

    # Engine-free tests that run standalone and exit 0; `ctest` runs them.
    enable_testing()
    foreach(_t test_json_helpers test_instance_paths
               test_game_date test_vassal_roster test_char_is_alive test_faction_war test_war_history test_clock_rate test_siege_attribution test_siege_view test_siege_view_pre_fix_control test_liege_walk test_realm_tally test_played_line test_line_watch test_frame_send test_engine_bool
               test_flush_scheduler test_pipeline
               test_debug_verbs test_fault_reply test_ipc_wiring test_game_thread_reads test_reader_fairness test_intent_lookup test_handoff_player
               add_claim_probe name_pending_probe tls_prologue_scan_probe
               latch_guarded_rows_probe
               test_action_args    # Built, never run by ctest
               test_war_scope test_pause_alarm test_council_task_family
               test_council_pin test_council_pin_dispatcher_arg_control   # the council-task pin (the control exits 0 only on its exact rows)
               test_council_task_target   # County task target province + progress
               test_script_templates
               test_offered_wars       # A war asked for is on the game's own list
               test_cb_option_list     # That list may outgrow the bridge's buffer
               test_event_rules        # Event answer table
               test_scope_wait         # The arm waits out another thread's scope
               test_truce_read         # A truce is one character's relation slot
               test_window_facts       # Hook dates, trait likes, a spouse is one ally
               test_opinion_value      # A reason of an opinion, faded to today
               test_read_gaps          # Unread and cut are named in the reply
               test_reply_reckoning    # Days to full strength; a war's total and side
               test_army_orders        # Army order switches + hold table
               test_ai_veto            # Veto table, hook decision, attempt ring
               test_holding_districts  # 1.21.2: the district and the place an order goes to
               test_game_state_hold    # The console call under the game's guard, and where a call was stuck
               test_asked_as_played    # The is_ai answer's scope, tickets, tables
               test_lifestyle_points   # Unspent perk points, prerequisites
               test_quit_game          # The one-shot of the game's own exit
               test_faction_demand     # Demand letters, refuse option, dynamic name
               test_monthly_currency   # Monthly prestige/piety change
               test_heir_line          # A stale heir cache; the holder's children first
               test_innovation_era     # An innovation's era, never a guess
               test_interaction_window # The people and the title an interaction's window offers
               test_family_ids         # A missing parent is no parent (the "sibling" relation)
               test_title_history      # Title-history date and type
               test_dejure_bar test_dejure_bar_pre_fix_control   # (the control exits 0 only on its marked rows)
               test_faction_power      # A faction's power threshold, only when it read
               test_armies_around      # Armies around a disband, others in named counties
               test_war_stance_record   # A stance row reads its own side's record
               test_decision_eval_plan  # No failure-key pass on a not-shown decision
               test_diag_dtor      # DIAG_OBJECT_DTOR is the engine's dtor
               test_console_call   # the console-handler ABI, both std::string layouts
               test_optional_id    # location_id absent -> missing_location_id
               test_listener_fd    # The socket lives only in the game process
               test_log_redact     # No token reaches the bridge log
               test_speed_ceiling) # A declared speed lifts the write ceiling
        add_test(NAME ${_t} COMMAND ${_t})
    endforeach()
    # The negative control exits 0 only when exactly its named rows FAIL (see
    # test_listener_fd.cpp kLegacyFails): not WILL_FAIL, which any nonzero
    # exit passes (the mkdtemp early return, rc 2, did; a signal does not).
    add_test(NAME test_listener_fd_legacy_control COMMAND test_listener_fd_legacy_control)
    # The action-log row decision and its wiring; the world-reset
    # acceptance (incl. the first-write-before-first-tick lane) and its
    # structural half (the drain samples the world before any queued write).
    add_test(NAME test_action_log_row
             COMMAND test_action_log_row ${CMAKE_CURRENT_SOURCE_DIR})
    add_test(NAME test_partition_share
             COMMAND test_partition_share
                     ${CMAKE_CURRENT_SOURCE_DIR}/../ck3agent/server/fixtures/partition_cases.json)
    add_test(NAME test_claim_rule
             COMMAND test_claim_rule ${CMAKE_CURRENT_SOURCE_DIR})
    add_test(NAME test_council_holder
             COMMAND test_council_holder ${CMAKE_CURRENT_SOURCE_DIR})
    add_test(NAME test_engine_id
             COMMAND test_engine_id ${CMAKE_CURRENT_SOURCE_DIR})
    add_test(NAME acceptance_world_reset COMMAND acceptance_world_reset)
    # The structural half lives in scripts/, which the public export does not
    # ship: registered only where it exists (the private tree).
    if(EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/../scripts/acceptance_world_reset.py)
        add_test(NAME acceptance_world_reset_structural
                 COMMAND ${CK3_PYTHON3} ${CMAKE_CURRENT_SOURCE_DIR}/../scripts/acceptance_world_reset.py
                         --structural-only)
    endif()
    # The ON build must fail the same assertions.
    add_test(NAME test_debug_verbs_negative_control
             COMMAND test_debug_verbs_negative_control)
    set_tests_properties(test_debug_verbs_negative_control PROPERTIES WILL_FAIL TRUE)
    add_test(NAME test_council_task_family_prefix_control COMMAND test_council_task_family_prefix_control)
    set_tests_properties(test_council_task_family_prefix_control PROPERTIES WILL_FAIL TRUE)
    add_test(NAME test_script_templates_raw_control COMMAND test_script_templates_raw_control)
    set_tests_properties(test_script_templates_raw_control PROPERTIES WILL_FAIL TRUE)
    # The demo switch: off in the default environment (the gate's refusal), on
    # with CK3_BRIDGE_DEMO=1; the call sites are read from the source.
    add_test(NAME test_demo_templates COMMAND test_demo_templates ${CMAKE_CURRENT_SOURCE_DIR})
    set_tests_properties(test_demo_templates PROPERTIES ENVIRONMENT "CK3_BRIDGE_DEMO=")
    add_test(NAME test_demo_templates_on COMMAND test_demo_templates ${CMAKE_CURRENT_SOURCE_DIR} expect_on)
    set_tests_properties(test_demo_templates_on PROPERTIES ENVIRONMENT "CK3_BRIDGE_DEMO=1")
    add_test(NAME test_demo_templates_raw_control COMMAND test_demo_templates_raw_control ${CMAKE_CURRENT_SOURCE_DIR})
    set_tests_properties(test_demo_templates_raw_control PROPERTIES WILL_FAIL TRUE ENVIRONMENT "CK3_BRIDGE_DEMO=")
    add_test(NAME test_console_call_prefix_control COMMAND test_console_call_prefix_control)
    set_tests_properties(test_console_call_prefix_control PROPERTIES WILL_FAIL TRUE)
    # The superseded war scope read must fail the same rows.
    add_test(NAME test_war_scope_prefix_control COMMAND test_war_scope_prefix_control)
    set_tests_properties(test_war_scope_prefix_control PROPERTIES WILL_FAIL TRUE)
    add_test(NAME test_war_stance_record_prefix_control COMMAND test_war_stance_record_prefix_control)
    set_tests_properties(test_war_stance_record_prefix_control PROPERTIES WILL_FAIL TRUE)
    add_test(NAME test_decision_eval_plan_prefix_control COMMAND test_decision_eval_plan_prefix_control)
    set_tests_properties(test_decision_eval_plan_prefix_control PROPERTIES WILL_FAIL TRUE)
    # The superseded location_id read must fail the absent rows.
    add_test(NAME test_optional_id_prefix_control COMMAND test_optional_id_prefix_control)
    set_tests_properties(test_optional_id_prefix_control PROPERTIES WILL_FAIL TRUE)
    # The superseded 64-bit read of a bool must fail the same checks.
    add_test(NAME test_engine_bool_prefix_control
             COMMAND test_engine_bool_prefix_control)
    set_tests_properties(test_engine_bool_prefix_control PROPERTIES WILL_FAIL TRUE)
    # The superseded reader must fail the same probe.
    add_test(NAME name_pending_probe_negative_control
             COMMAND name_pending_probe_negative_control)
    set_tests_properties(name_pending_probe_negative_control PROPERTIES WILL_FAIL TRUE)
    # B2 source censuses (python, no build products). Each has a
    # selftest (known-bad text MUST be flagged) and the B2 ones a control that
    # reads the tree as a debug build and MUST fail.
    # Each script is spelled out: release/export.py's bridge/test census
    # matches file names literally.
    set(_census_private_file_opens ${CMAKE_CURRENT_SOURCE_DIR}/test/check_private_file_opens.py)
    set(_census_raw_pointer_inputs ${CMAKE_CURRENT_SOURCE_DIR}/test/check_raw_pointer_inputs.py)
    set(_census_no_va_output       ${CMAKE_CURRENT_SOURCE_DIR}/test/check_no_va_output.py)
    # No handler resolves an unnamed actor outside actor_resolve.h.
    set(_census_actor_resolution   ${CMAKE_CURRENT_SOURCE_DIR}/test/check_actor_resolution.py)
    foreach(_c private_file_opens raw_pointer_inputs no_va_output actor_resolution)
        add_test(NAME ${_c}
                 COMMAND ${CK3_PYTHON3} ${_census_${_c}} ${CMAKE_CURRENT_SOURCE_DIR})
        add_test(NAME ${_c}_selftest
                 COMMAND ${CK3_PYTHON3} ${_census_${_c}} --selftest)
    endforeach()
    # No GNU-only construct in a file the Windows (cl.exe) build
    # compiles; the files are read from this CMakeLists.txt's Windows branch.
    set(_census_msvc_portable ${CMAKE_CURRENT_SOURCE_DIR}/test/check_msvc_portable.py)
    add_test(NAME msvc_portable
             COMMAND ${CK3_PYTHON3} ${_census_msvc_portable} ${CMAKE_CURRENT_SOURCE_DIR})
    add_test(NAME msvc_portable_selftest
             COMMAND ${CK3_PYTHON3} ${_census_msvc_portable} --selftest)
    # The stand-in lint itself runs only in a clang-cl Windows build; its AST
    # reader (same-type reinterpret_cast, cl.exe C2440) is checked here on canned
    # dump text so a Linux build reds when the reader breaks.
    add_test(NAME msvc_standin_lint_selftest
             COMMAND ${CK3_PYTHON3} ${CMAKE_CURRENT_SOURCE_DIR}/cmake/msvc_standin_lint.py --selftest)
    foreach(_c raw_pointer_inputs no_va_output)
        add_test(NAME ${_c}_debug_control
                 COMMAND ${CK3_PYTHON3} ${_census_${_c}} --include-debug
                         ${CMAKE_CURRENT_SOURCE_DIR})
        set_tests_properties(${_c}_debug_control PROPERTIES WILL_FAIL TRUE)
    endforeach()

    # Log rotation reopens O_EXCL|O_NOFOLLOW at 0600. Was
    # run only by a host acceptance script. Exit 3 = cannot set up (skip).
    # EXISTS: release/manifest.toml still excludes the probe from the public
    # tree; drop that exclusion and the public ctest runs it too.
    if(EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/test/log_rotate_probe.cpp)
        add_executable(log_rotate_probe test/log_rotate_probe.cpp)
        target_include_directories(log_rotate_probe PRIVATE
            ${CMAKE_CURRENT_SOURCE_DIR}/include
            ${CMAKE_CURRENT_SOURCE_DIR}/../re/offsets
            ${CMAKE_CURRENT_SOURCE_DIR}/third_party)
        add_test(NAME log_rotate_probe COMMAND log_rotate_probe)
        set_tests_properties(log_rotate_probe PROPERTIES SKIP_RETURN_CODE 3)
    endif()

    # The shipped .so carries none of the debug handlers.
    if(NOT CK3_BRIDGE_DEBUG_VERBS)
        add_test(NAME debug_verbs_not_linked
                 COMMAND ${CK3_PYTHON3}
                         ${CMAKE_CURRENT_SOURCE_DIR}/test/check_debug_verbs_not_linked.py
                         $<TARGET_FILE:ck3_bridge>)
    endif()
endif()

# -----------------------------------------------------------------------------
# ck3mapgen: standalone build-time map-processor (bakes ck3map.bin).
# OPT-IN so it never affects the default libck3_bridge.so build. Enable with:
#   cmake -DCK3_BUILD_MAPGEN=ON ..
# It is fully self-contained (its own CMakeLists, only stb_image.h + stdlib);
# its own README (bridge/tools/ck3mapgen) has the build and run steps.
# -----------------------------------------------------------------------------
option(CK3_BUILD_MAPGEN "Build the standalone ck3mapgen map-processor" OFF)
if(CK3_BUILD_MAPGEN)
    add_subdirectory(tools/ck3mapgen)
endif()
