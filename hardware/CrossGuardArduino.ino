const int RED_LED = 8;
const int YELLOW_LED = 9;
const int GREEN_LED = 10;
const int BUZZER = 11;

void setRisk(const String &command) {
  digitalWrite(RED_LED, LOW);
  digitalWrite(YELLOW_LED, LOW);
  digitalWrite(GREEN_LED, LOW);
  digitalWrite(BUZZER, LOW);

  if (command == "SAFE") {
    digitalWrite(GREEN_LED, HIGH);
  } else if (command == "CAUTION") {
    digitalWrite(YELLOW_LED, HIGH);
  } else if (command == "DANGER") {
    digitalWrite(RED_LED, HIGH);
    digitalWrite(BUZZER, HIGH);
  }
}

void setup() {
  pinMode(RED_LED, OUTPUT);
  pinMode(YELLOW_LED, OUTPUT);
  pinMode(GREEN_LED, OUTPUT);
  pinMode(BUZZER, OUTPUT);
  Serial.begin(9600);
  setRisk("SAFE");
}

void loop() {
  if (!Serial.available()) {
    return;
  }

  String command = Serial.readStringUntil('\n');
  command.trim();
  if (command == "SAFE" || command == "CAUTION" || command == "DANGER") {
    setRisk(command);
    Serial.print("ACK: ");
    Serial.println(command);
  } else {
    Serial.println("ERR: UNKNOWN COMMAND");
  }
}
