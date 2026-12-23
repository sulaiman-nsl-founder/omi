#ifndef AUDIO_PDM_H
#define AUDIO_PDM_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define AUDIO_PDM_SAMPLE_RATE 16000U
#define AUDIO_PDM_FRAME_SAMPLES 320U

typedef void (*audio_pdm_frame_cb_t)(const int16_t *samples, size_t sample_count, uint32_t frame_idx);

int audio_pdm_init(audio_pdm_frame_cb_t cb);
int audio_pdm_set_streaming(bool enabled);

#endif /* AUDIO_PDM_H */
