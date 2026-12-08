#pragma once
#include <stdint.h>

// Mapeamento de pinos gerado pelo ESP Visual IDE
// Placa: ESP32 DEVKIT V1 (30 pinos) | MCU: ESP32-WROOM-32 (ESP32-D0WDQ6)

constexpr uint8_t PIN_LED_STATUS = 2; // GPIO2 | Pino físico P27 (D2) | modo: digital_out | LED azul onboard de heartbeat
constexpr uint8_t PIN_DHT22_DATA = 4; // GPIO4 | Pino físico P26 (D4) | modo: digital_in | Barramento DATA do sensor DHT22
constexpr uint8_t PIN_VENTILADOR_PWM = 18; // GPIO18 | Pino físico P22 (D18) | modo: pwm | Saida PWM para controle do ventilador
constexpr uint8_t PIN_SOLO_ADC1 = 32; // GPIO32 | Pino físico P6 (D32) | modo: adc | Sensor analogico de umidade do solo (ADC1 compativel com Wi-Fi)
