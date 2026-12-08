// Exemplo de sketch Arduino (.ino) existente sem arquivo .espide.json
// Pode ser aberto diretamente no ESP Visual IDE via "Abrir / Gerar ESP".

#define PIN_LED 2
#define PIN_BOTAO 18

int tempo_ms = 300;
bool estado_botao = false;

void setup() {
  Serial.begin(115200);
  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_BOTAO, INPUT_PULLUP);
  Serial.println("Sketch Arduino ESP32 carregado!");
}

void loop() {
  estado_botao = digitalRead(PIN_BOTAO);
  digitalWrite(PIN_LED, HIGH);
  delay(tempo_ms);
  digitalWrite(PIN_LED, LOW);
  delay(tempo_ms);
}
