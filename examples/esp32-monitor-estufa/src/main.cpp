// ===========================================================================
// ESP Visual IDE — Firmware C++ gerado automaticamente
// Projeto : ESP32 Monitor de Estufa
// Placa   : ESP32 DEVKIT V1 (30 pinos) (doit.esp32-devkit-v1-30pin)
// MCU     : ESP32-WROOM-32 (ESP32-D0WDQ6) (espressif.esp32-wroom-32)
// ===========================================================================

#include <Arduino.h>
#include <DHT.h>
#include "pins.h"

// <<< USER_CODE_BEGIN:includes >>>
// <<< USER_CODE_END:includes >>>

// Instâncias de bibliotecas / módulos
DHT dht_4(PIN_DHT22_DATA, DHT22);

// Variáveis do projeto
int32_t intervalo_leitura_ms = 2000; // Periodo entre ciclos de leitura (ms)
float temperatura_c = 0.0f; // Ultima temperatura lida do DHT22
int32_t umidade_solo = 0; // Leitura ADC 12 bits (0-4095)
const float limite_temp_c = 28.0f; // Limiar de acionamento do ventilador

// <<< USER_CODE_BEGIN:helpers >>>
// <<< USER_CODE_END:helpers >>>

void setup() {
  pinMode(PIN_DHT22_DATA, INPUT_PULLUP);
  pinMode(PIN_VENTILADOR_PWM, OUTPUT);
  pinMode(PIN_SOLO_ADC1, INPUT);
  Serial.begin(115200);
  pinMode(PIN_LED_STATUS, OUTPUT);
  dht_4.begin();
  Serial.println("Monitor de Estufa ESP32 iniciado!");
  // <<< USER_CODE_BEGIN:setup_extra >>>
  // <<< USER_CODE_END:setup_extra >>>
}

void loop() {
  digitalWrite(PIN_LED_STATUS, HIGH);
  temperatura_c = dht_4.readTemperature();
  umidade_solo = analogRead(PIN_SOLO_ADC1);
  Serial.println(temperatura_c);
  analogWrite(PIN_VENTILADOR_PWM, 180);
  digitalWrite(PIN_LED_STATUS, LOW);
  delay(intervalo_leitura_ms);
  // <<< USER_CODE_BEGIN:loop_extra >>>
  // <<< USER_CODE_END:loop_extra >>>
}
