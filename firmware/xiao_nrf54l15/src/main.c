#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>

#include "audio_pdm.h"
#include "ble_omi.h"
#include "led_status.h"
#include "opus_enc.h"

LOG_MODULE_REGISTER(main, CONFIG_LOG_DEFAULT_LEVEL);

static void on_ble_state(bool connected, bool streaming)
{
	if (streaming) {
		led_status_set(LED_STATUS_STREAMING);
	} else if (connected) {
		led_status_set(LED_STATUS_CONNECTED_IDLE);
	} else {
		led_status_set(LED_STATUS_ADVERTISING);
	}
}

static void on_opus_packet(const uint8_t *opus_data, size_t len, uint32_t frame_idx)
{
	ARG_UNUSED(frame_idx);

	int err = ble_omi_send_opus(opus_data, len);
	if (err < 0) {
		LOG_DBG("ble_omi_send_opus returned %d", err);
	}
}

static void on_pcm_frame(const int16_t *samples, size_t sample_count, uint32_t frame_idx)
{
	if (!ble_omi_is_streaming()) {
		return;
	}

	(void)opus_enc_push_pcm(samples, sample_count, frame_idx);
}

int main(void)
{
	int err;

	LOG_INF("Omi XIAO nRF54L15 Sense Phase 0 starting");

	err = led_status_init();
	if (err < 0) {
		LOG_ERR("led_status_init failed (err %d)", err);
		return err;
	}
	led_status_set(LED_STATUS_ADVERTISING);

	err = ble_omi_init(on_ble_state);
	if (err < 0) {
		LOG_ERR("ble_omi_init failed (err %d)", err);
		return err;
	}

	err = opus_enc_init(on_opus_packet);
	if (err < 0) {
		LOG_ERR("opus_enc_init failed (err %d)", err);
		return err;
	}

	err = audio_pdm_init(on_pcm_frame);
	if (err < 0) {
		LOG_ERR("audio_pdm_init failed (err %d)", err);
		return err;
	}

	LOG_INF("Omi XIAO firmware initialized");
	return 0;
}
