#include "opus_enc.h"

#include <errno.h>
#include <string.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/atomic.h>
#include <zephyr/sys/ring_buffer.h>

#include "opus.h"

LOG_MODULE_REGISTER(opus_enc, CONFIG_LOG_DEFAULT_LEVEL);

#define OPUS_ENC_QUEUE_FRAMES 16U
#define OPUS_ENC_STACK_SIZE 20480
#define OPUS_ENC_THREAD_PRIO 7
#define OPUS_ENC_DROP_WARN_INTERVAL_MS 2000

struct opus_pcm_frame {
	uint32_t frame_idx;
	int16_t samples[OPUS_ENC_FRAME_SAMPLES];
};

static uint8_t pcm_ring_storage[OPUS_ENC_QUEUE_FRAMES * sizeof(struct opus_pcm_frame)];
static struct ring_buf pcm_ring;
static struct k_spinlock pcm_ring_lock;
K_SEM_DEFINE(opus_data_sem, 0, 1);

__aligned(4) static uint8_t m_opus_encoder[10916];
static OpusEncoder *const m_opus_state = (OpusEncoder *)m_opus_encoder;

K_THREAD_STACK_DEFINE(opus_enc_stack, OPUS_ENC_STACK_SIZE);
static struct k_thread opus_enc_thread;

static opus_enc_packet_cb_t packet_callback;
static atomic_t initialized = ATOMIC_INIT(0);
static int64_t last_drop_warn_ms;

static void opus_enc_thread_fn(void *p1, void *p2, void *p3)
{
	ARG_UNUSED(p1);
	ARG_UNUSED(p2);
	ARG_UNUSED(p3);

	struct opus_pcm_frame frame;
	uint8_t opus_out[OPUS_ENC_MAX_PACKET_BYTES];

	while (1) {
		k_sem_take(&opus_data_sem, K_FOREVER);

		for (;;) {
			uint32_t got = 0;
			k_spinlock_key_t key = k_spin_lock(&pcm_ring_lock);
			if (ring_buf_size_get(&pcm_ring) >= sizeof(frame)) {
				got = ring_buf_get(&pcm_ring, (uint8_t *)&frame, sizeof(frame));
			}
			k_spin_unlock(&pcm_ring_lock, key);

			if (got != sizeof(frame)) {
				break;
			}

			opus_int32 encoded_len = opus_encode(m_opus_state,
							     frame.samples,
							     OPUS_ENC_FRAME_SAMPLES,
							     opus_out,
							     sizeof(opus_out));
			if (encoded_len < 0) {
				LOG_WRN("opus_encode failed: %d", (int)encoded_len);
				continue;
			}

			if (packet_callback != NULL && encoded_len > 0) {
				packet_callback(opus_out, (size_t)encoded_len, frame.frame_idx);
			}
		}
	}
}

int opus_enc_init(opus_enc_packet_cb_t cb)
{
	if (cb == NULL) {
		return -EINVAL;
	}
	if (atomic_get(&initialized) != 0) {
		return -EALREADY;
	}

	int opus_size = opus_encoder_get_size(1);
	LOG_INF("Opus encoder state size: %d bytes (buffer %u bytes)",
		opus_size, (unsigned int)sizeof(m_opus_encoder));
	if (opus_size <= 0 || (size_t)opus_size > sizeof(m_opus_encoder)) {
		LOG_ERR("Opus encoder buffer too small: need %d, have %u",
			opus_size, (unsigned int)sizeof(m_opus_encoder));
		return -ENOMEM;
	}

	int err = opus_encoder_init(m_opus_state,
				    OPUS_ENC_SAMPLE_RATE,
				    1,
				    OPUS_APPLICATION_RESTRICTED_LOWDELAY);
	if (err != OPUS_OK) {
		LOG_ERR("opus_encoder_init failed: %d", err);
		return -EINVAL;
	}

	if (opus_encoder_ctl(m_opus_state, OPUS_SET_BITRATE(32000)) != OPUS_OK ||
	    opus_encoder_ctl(m_opus_state, OPUS_SET_VBR(1)) != OPUS_OK ||
	    opus_encoder_ctl(m_opus_state, OPUS_SET_VBR_CONSTRAINT(0)) != OPUS_OK ||
	    opus_encoder_ctl(m_opus_state, OPUS_SET_COMPLEXITY(3)) != OPUS_OK ||
	    opus_encoder_ctl(m_opus_state, OPUS_SET_SIGNAL(OPUS_SIGNAL_VOICE)) != OPUS_OK ||
	    opus_encoder_ctl(m_opus_state, OPUS_SET_LSB_DEPTH(16)) != OPUS_OK ||
	    opus_encoder_ctl(m_opus_state, OPUS_SET_DTX(0)) != OPUS_OK ||
	    opus_encoder_ctl(m_opus_state, OPUS_SET_INBAND_FEC(0)) != OPUS_OK ||
	    opus_encoder_ctl(m_opus_state, OPUS_SET_PACKET_LOSS_PERC(0)) != OPUS_OK) {
		LOG_ERR("opus_encoder_ctl configuration failed");
		return -EINVAL;
	}

	ring_buf_init(&pcm_ring, sizeof(pcm_ring_storage), pcm_ring_storage);
	packet_callback = cb;

	k_tid_t tid = k_thread_create(&opus_enc_thread,
				      opus_enc_stack,
				      K_THREAD_STACK_SIZEOF(opus_enc_stack),
				      opus_enc_thread_fn,
				      NULL,
				      NULL,
				      NULL,
				      K_PRIO_PREEMPT(OPUS_ENC_THREAD_PRIO),
				      0,
				      K_NO_WAIT);
	if (tid == NULL) {
		packet_callback = NULL;
		return -ENOMEM;
	}
	k_thread_name_set(tid, "opus_enc");

	atomic_set(&initialized, 1);
	return 0;
}

int opus_enc_push_pcm(const int16_t *samples, size_t sample_count, uint32_t frame_idx)
{
	if (atomic_get(&initialized) == 0) {
		return -EAGAIN;
	}
	if (samples == NULL || sample_count != OPUS_ENC_FRAME_SAMPLES) {
		return -EINVAL;
	}

	struct opus_pcm_frame frame;
	frame.frame_idx = frame_idx;
	memcpy(frame.samples, samples, sizeof(frame.samples));

	k_spinlock_key_t key = k_spin_lock(&pcm_ring_lock);
	uint32_t space = ring_buf_space_get(&pcm_ring);
	uint32_t put = 0;
	if (space >= sizeof(frame)) {
		put = ring_buf_put(&pcm_ring, (const uint8_t *)&frame, sizeof(frame));
	}
	k_spin_unlock(&pcm_ring_lock, key);

	if (put != sizeof(frame)) {
		int64_t now = k_uptime_get();
		if (now - last_drop_warn_ms >= OPUS_ENC_DROP_WARN_INTERVAL_MS) {
			last_drop_warn_ms = now;
			LOG_WRN("Opus PCM queue full, dropping frame %u", frame_idx);
		}
		return -ENOMEM;
	}

	k_sem_give(&opus_data_sem);
	return 0;
}
