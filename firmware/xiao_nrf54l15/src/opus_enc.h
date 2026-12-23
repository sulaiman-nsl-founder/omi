#ifndef OPUS_ENC_H
#define OPUS_ENC_H

#include <stddef.h>
#include <stdint.h>

#define OPUS_ENC_SAMPLE_RATE 16000U
#define OPUS_ENC_FRAME_SAMPLES 320U
#define OPUS_ENC_MAX_PACKET_BYTES 160U

typedef void (*opus_enc_packet_cb_t)(const uint8_t *opus_data, size_t len, uint32_t frame_idx);

int opus_enc_init(opus_enc_packet_cb_t cb);
int opus_enc_push_pcm(const int16_t *samples, size_t sample_count, uint32_t frame_idx);

#endif /* OPUS_ENC_H */
