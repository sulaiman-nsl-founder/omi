cmake_minimum_required(VERSION 3.20.0)

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(omi_xiao_nrf54l15)

set(OPUS_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../omi/firmware/omi/src/lib/core/lib/opus-1.2.1")
file(GLOB OPUS_SOURCES CONFIGURE_DEPENDS "${OPUS_DIR}/*.c")

zephyr_library_named(opus_xiao)
zephyr_library_sources(${OPUS_SOURCES})
zephyr_library_include_directories(${OPUS_DIR})

target_compile_definitions(opus_xiao PRIVATE
    OPUS_BUILD
    VAR_ARRAYS
    FIXED_POINT
    DISABLE_FLOAT_API
    HAVE_LRINT
    HAVE_LRINTF
    CONFIG_OPUS_MODE_CELT=1
    CONFIG_OPUS_MODE_SILK=2
    CONFIG_OPUS_MODE_HYBRID=3
    CONFIG_OPUS_MODE=1
)

target_compile_options(opus_xiao PRIVATE
    -O2
    -Wno-stringop-overread
    -Wno-unused-variable
    -Wno-maybe-uninitialized
)

target_sources(app PRIVATE
    src/main.c
    src/audio_pdm.c
    src/opus_enc.c
    src/ble_omi.c
    src/led_status.c
)

target_include_directories(app PRIVATE
    src
    ${OPUS_DIR}
)

target_link_libraries(app PRIVATE opus_xiao)
