#include "led_status.h"

#include <errno.h>
#include <stdbool.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/atomic.h>

LOG_MODULE_REGISTER(led_status, CONFIG_LOG_DEFAULT_LEVEL);

#define LED_ADV_ON_MS 100
#define LED_ADV_OFF_MS 900
#define LED_STREAM_ON_MS 50
#define LED_STREAM_OFF_MS 200

BUILD_ASSERT(DT_NODE_HAS_STATUS(DT_ALIAS(led0), okay), "led0 devicetree alias is missing or disabled");

static const struct gpio_dt_spec led0 = GPIO_DT_SPEC_GET(DT_ALIAS(led0), gpios);
static struct k_spinlock led_lock;
static enum led_status_mode current_mode = LED_STATUS_ADVERTISING;
static bool led_on;
static atomic_t initialized = ATOMIC_INIT(0);

static void led_work_handler(struct k_work *work);
static K_WORK_DELAYABLE_DEFINE(led_work, led_work_handler);

static void led_work_handler(struct k_work *work)
{
	ARG_UNUSED(work);

	enum led_status_mode mode;
	bool next_on;
	int32_t next_delay_ms = -1;

	k_spinlock_key_t key = k_spin_lock(&led_lock);
	mode = current_mode;
	if (mode == LED_STATUS_CONNECTED_IDLE) {
		led_on = true;
		next_on = true;
	} else if (mode == LED_STATUS_STREAMING) {
		led_on = !led_on;
		next_on = led_on;
		next_delay_ms = next_on ? LED_STREAM_ON_MS : LED_STREAM_OFF_MS;
	} else {
		led_on = !led_on;
		next_on = led_on;
		next_delay_ms = next_on ? LED_ADV_ON_MS : LED_ADV_OFF_MS;
	}
	k_spin_unlock(&led_lock, key);

	(void)gpio_pin_set_dt(&led0, next_on ? 1 : 0);

	if (next_delay_ms > 0) {
		k_work_reschedule(&led_work, K_MSEC(next_delay_ms));
	}
}

int led_status_init(void)
{
	if (!gpio_is_ready_dt(&led0)) {
		LOG_ERR("led0 GPIO device is not ready");
		return -ENODEV;
	}

	int err = gpio_pin_configure_dt(&led0, GPIO_OUTPUT_INACTIVE);
	if (err < 0) {
		LOG_ERR("led0 gpio_pin_configure_dt failed (err %d)", err);
		return err;
	}

	k_spinlock_key_t key = k_spin_lock(&led_lock);
	current_mode = LED_STATUS_ADVERTISING;
	led_on = false;
	k_spin_unlock(&led_lock, key);

	atomic_set(&initialized, 1);
	k_work_reschedule(&led_work, K_NO_WAIT);
	return 0;
}

void led_status_set(enum led_status_mode mode)
{
	if (atomic_get(&initialized) == 0) {
		return;
	}

	k_spinlock_key_t key = k_spin_lock(&led_lock);
	bool changed = (current_mode != mode);
	current_mode = mode;
	if (changed) {
		led_on = false;
	}
	k_spin_unlock(&led_lock, key);

	if (changed || mode == LED_STATUS_CONNECTED_IDLE) {
		k_work_reschedule(&led_work, K_NO_WAIT);
	}
}
