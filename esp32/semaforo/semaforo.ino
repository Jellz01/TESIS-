// esp32/semaforo/semaforo.ino
// Semáforo de 2 vías con ESP32 DevKit + módulo de relés (activo en LOW).
// Recibe por Serial la decisión de Python (YOLO):  "S1,30\n"
//   S1 / S2 = vía con prioridad, 30 = segundos de verde para esa vía.
//   La otra vía recibe CICLO_VERDE - 30 = 8 s.
// La decisión se aplica al empezar el siguiente ciclo (nunca corta un verde a la mitad).
// Si no llega un mensaje válido en 10 s, vuelve al plan de tiempo fijo (19/19 s)
// y retoma la IA cuando vuelvan los mensajes. Valores fuera de 8-30 se ignoran.
// Sin WiFi ni Bluetooth. Placa en el IDE: "ESP32 Dev Module".

// ---------- Pines (relé) ----------
const int V1 = 32;  // IN1 K1 Verde vía 1
const int A1 = 33;  // IN2 K2 Amarillo vía 1
const int V2 = 25;  // IN3 K3 Verde vía 2
const int A2 = 26;  // IN4 K4 Amarillo vía 2
const int R1 = 27;  // IN5 K5 Rojo vía 1
const int R2 = 23;  // IN6 K6 Rojo vía 2
const int PINES[6] = {V1, A1, V2, A2, R1, R2};

#define ON  LOW     // módulo activo en LOW
#define OFF HIGH

// ---------- Tiempos (segundos) — iguales a controller.py ----------
const int T_MIN       = 8;
const int T_MAX       = 30;
const int CICLO_VERDE = 38;   // T_MIN + T_MAX
const unsigned long AMARILLO = 3;
const unsigned long DESPEJE  = 1;
const unsigned long ARRANQUE = 3;
const int VERDE_FIJO_1 = 19;               // plan de tiempo fijo (sin IA)
const int VERDE_FIJO_2 = 19;
const unsigned long TIMEOUT_IA = 10000UL;  // ms sin mensajes válidos -> plan fijo

// Pruebas: Serial por USB. Enlace final: Serial2 (RX=16, TX=17).
#define ENLACE Serial
// #define ENLACE Serial2

// ---------- Estado ----------
enum Fase { INICIO, VERDE_1, AMARILLO_1, DESPEJE_1, VERDE_2, AMARILLO_2, DESPEJE_2 };
Fase fase = INICIO;
unsigned long inicioFase = 0;
unsigned long duracionFase = ARRANQUE * 1000UL;

int verdeSiguiente[3] = {0, 19, 19};   // última decisión recibida (s) para vía 1 y 2
int verdeCiclo[3]     = {0, 19, 19};   // tiempos del ciclo en curso
String buffer = "";
unsigned long ultimoMensaje = 0;       // millis() del último mensaje válido
bool hayIA = false;

void luces(bool r1, bool a1, bool v1, bool r2, bool a2, bool v2) {
  for (int i = 0; i < 6; i++) digitalWrite(PINES[i], OFF);   // primero todo apagado
  digitalWrite(R1, r1 ? ON : OFF);
  digitalWrite(A1, a1 ? ON : OFF);
  digitalWrite(V1, v1 ? ON : OFF);
  digitalWrite(R2, r2 ? ON : OFF);
  digitalWrite(A2, a2 ? ON : OFF);
  digitalWrite(V2, v2 ? ON : OFF);
}

void entrar(Fase f) {
  fase = f;
  inicioFase = millis();
  switch (f) {
    case INICIO:     luces(1,0,0, 1,0,0); duracionFase = ARRANQUE * 1000UL; break;
    case VERDE_1:
      // Inicio de ciclo: usar la recomendación de la IA solo si es reciente
      if (hayIA && millis() - ultimoMensaje <= TIMEOUT_IA) {
        verdeCiclo[1] = verdeSiguiente[1];
        verdeCiclo[2] = verdeSiguiente[2];
        ENLACE.printf("Ciclo IA: S1 verde %d s, S2 verde %d s\n", verdeCiclo[1], verdeCiclo[2]);
      } else {
        verdeCiclo[1] = VERDE_FIJO_1;
        verdeCiclo[2] = VERDE_FIJO_2;
        ENLACE.printf("Ciclo FIJO (sin IA): S1 %d s, S2 %d s\n", verdeCiclo[1], verdeCiclo[2]);
      }
      luces(0,0,1, 1,0,0); duracionFase = verdeCiclo[1] * 1000UL; break;
    case AMARILLO_1: luces(0,1,0, 1,0,0); duracionFase = AMARILLO * 1000UL; break;
    case DESPEJE_1:  luces(1,0,0, 1,0,0); duracionFase = DESPEJE * 1000UL;  break;
    case VERDE_2:    luces(1,0,0, 0,0,1); duracionFase = verdeCiclo[2] * 1000UL; break;
    case AMARILLO_2: luces(1,0,0, 0,1,0); duracionFase = AMARILLO * 1000UL; break;
    case DESPEJE_2:  luces(1,0,0, 1,0,0); duracionFase = DESPEJE * 1000UL;  break;
  }
}

void siguienteFase() {
  switch (fase) {
    case INICIO:     entrar(VERDE_1);    break;
    case VERDE_1:    entrar(AMARILLO_1); break;
    case AMARILLO_1: entrar(DESPEJE_1);  break;
    case DESPEJE_1:  entrar(VERDE_2);    break;
    case VERDE_2:    entrar(AMARILLO_2); break;
    case AMARILLO_2: entrar(DESPEJE_2);  break;
    case DESPEJE_2:  entrar(VERDE_1);    break;
  }
}

// Procesa "S1,30" o "S2,24"
void procesarLinea(String linea) {
  linea.trim();
  int via, seg;
  if (sscanf(linea.c_str(), "S%d,%d", &via, &seg) == 2 &&
      (via == 1 || via == 2) && seg >= T_MIN && seg <= T_MAX) {
    int otra = (via == 1) ? 2 : 1;
    verdeSiguiente[via]  = seg;
    verdeSiguiente[otra] = constrain(CICLO_VERDE - seg, T_MIN, T_MAX);
    ultimoMensaje = millis();
    hayIA = true;
    ENLACE.printf("OK S%d=%d S%d=%d\n", via, seg, otra, verdeSiguiente[otra]);
  } else if (linea.length() > 0) {
    ENLACE.printf("IGNORADO: %s\n", linea.c_str());
  }
}

void leerSerial() {
  while (ENLACE.available()) {
    char c = ENLACE.read();
    if (c == '\n') { procesarLinea(buffer); buffer = ""; }
    else if (c != '\r' && buffer.length() < 32) buffer += c;
  }
}

void setup() {
  // Primero los 6 relés en HIGH (apagados) para no sobrecargar el USB
  for (int i = 0; i < 6; i++) { digitalWrite(PINES[i], OFF); pinMode(PINES[i], OUTPUT); digitalWrite(PINES[i], OFF); }
  Serial.begin(115200);
  // Serial2.begin(115200, SERIAL_8N1, 16, 17);   // enlace final
  delay(200);
  ENLACE.println("Semaforo listo. Formato: S1,30 o S2,30");
  entrar(INICIO);
}

void loop() {
  leerSerial();                                  // siempre escuchando
  if (millis() - inicioFase >= duracionFase) siguienteFase();
}
