#include "audio_pdm.h"

#include <errno.h>
#include <zephyr/audio/dmic.h>
#include <zephyr/device.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/atomic.h>

LOG_MODULE_REGISTER(audio_pdm, CONFIG_LOG_DEFAULT_LEVEL);

#define AUDIO_PDM_SAMPLE_BITS 16U
#define AUDIO_PDM_CHANNELS 1U
#define AUDIO_PDM_BLOCK_BYTES (AUDIO_PDM_FRAME_SAMPLES * sizeof(int16_t))
#define AUDIO_PDM_BLOCK_COUNT 8U
#define AUDIO_PDM_READ_TIMEOUT_MS 1000
#define AUDIO_PDM_STACK_SIZE 2048
#define AUDIO_PDM_THREAD_PRIO 5

K_MEM_SLAB_DEFINE_STATIC(dmic_mem_slab, AUDIO_PDM_BLOCK_BYTES, AUDIO_PDM_BLOCK_COUNT, 4);
K_THREAD_STACK_DEFINE(audio_pdm_stack, AUDIO_PDM_STACK_SIZE);

static struct k_thread audio_pdm_thread;
static const struct device *const dmic_dev = DEVICE_DT_GET(DT_NODELABEL(pdm20));

static audio_pdm_frame_cb_t frame_callback;
static atomic_t streaming_enabled = ATOMIC_INIT(1);
static atomic_t initialized = ATOMIC_INIT(0);

static void audio_pdm_thread_fn(void *p1, void *p2, void *p3)
{
	ARG_UNUSED(p1);
	ARG_UNUSED(p2);
	ARG_UNUSED(p3);

	uint32_t frame_idx = 0;

	while (1) {
		void *buffer = NULL;
		uint32_t size = 0;
		int err = dmic_read(dmic_dev, 0, &buffer, &size, AUDIO_PDM_READ_TIMEOUT_MS);
		if (err < 0) {
			if (err != -EAGAIN && err != -ETIMEDOUT) {
				LOG_WRN("dmic_read failed (err %d)", err);
				k_msleep(10);
			}
			continue;
		}

		if (buffer != NULL) {
			if (atomic_get(&streaming_enabled) != 0 && frame_callback != NULL &&
			    size >= sizeof(int16_t)) {
				size_t sample_count = size / sizeof(int16_t);
				if (sample_count > AUDIO_PDM_FRAME_SAMPLES) {
					sample_count = AUDIO_PDM_FRAME_SAMPLES;
				}
				frame_callback((const int16_t *)buffer, sample_count, frame_idx);
			}
			frame_idx++;
			k_mem_slab_free(&dmic_mem_slab, buffer);
		}
	}
}

int audio_pdm_init(audio_pdm_frame_cb_t cb)
{
	if (cb == NULL) {
		return -EINVAL;
	}
	if (atomic_get(&initialized) != 0) {
		return -EALREADY;
	}

	if (!device_is_ready(dmic_dev)) {
		LOG_ERR("DMIC device pdm20 is not ready");
		return -ENODEV;
	}

	struct pcm_stream_cfg stream = {
		.pcm_rate = AUDIO_PDM_SAMPLE_RATE,
		.pcm_width = AUDIO_PDM_SAMPLE_BITS,
		.block_size = AUDIO_PDM_BLOCK_BYTES,
		.mem_slab = &dmic_mem_slab,
	};

	struct dmic_cfg cfg = {
		.io = {
			.min_pdm_clk_freq = 1000000U,
			.max_pdm_clk_freq = 3500000U,
			.min_pdm_clk_dc = 40U,
			.max_pdm_clk_dc = 60U,
		},
		.streams = &stream,
		.channel = {
			.req_num_streams = 1U,
			.req_num_chan = AUDIO_PDM_CHANNELS,
			.req_chan_map_lo = dmic_build_channel_map(0, 0, PDM_CHAN_LEFT),
		},
	};

	int err = dmic_configure(dmic_dev, &cfg);
	if (err < 0) {
		LOG_ERR("dmic_configure failed (err %d)", err);
		return err;
	}

	frame_callback = cb;

	err = dmic_trigger(dmic_dev, DMIC_TRIGGER_START);
	if (err < 0) {
		LOG_ERR("dmic_trigger(START) failed (err %d)", err);
		frame_callback = NULL;
		return err;
	}

	k_tid_t tid = k_thread_create(&audio_pdm_thread,
				      audio_pdm_stack,
				      K_THREAD_STACK_SIZEOF(audio_pdm_stack),
				      audio_pdm_thread_fn,
				      NULL,
				      NULL,
				      NULL,
				      K_PRIO_PREEMPT(AUDIO_PDM_THREAD_PRIO),
				      0,
				      K_NO_WAIT);
	if (tid == NULL) {
		(void)dmic_trigger(dmic_dev, DMIC_TRIGGER_STOP);
		frame_callback = NULL;
		return -ENOMEM;
	}
	k_thread_name_set(tid, "audio_pdm");

	atomic_set(&initialized, 1);
	LOG_INF("PDM audio capture started (%u Hz, %u samples/block)",
		AUDIO_PDM_SAMPLE_RATE, AUDIO_PDM_FRAME_SAMPLES);
	return 0;
}

int audio_pdm_set_streaming(bool enabled)
{
	atomic_set(&streaming_enabled, enabled ? 1 : 0);
	return 0;
}
