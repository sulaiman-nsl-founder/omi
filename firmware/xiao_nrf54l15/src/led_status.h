#ifndef LED_STATUS_H
#define LED_STATUS_H

enum led_status_mode {
	LED_STATUS_ADVERTISING = 0,
	LED_STATUS_CONNECTED_IDLE,
	LED_STATUS_STREAMING,
};

int led_status_init(void);
void led_status_set(enum led_status_mode mode);

#endif /* LED_STATUS_H */
