#include "config.h"
#include "protocol.h"
#include "sensors.h"
#include <Arduino.h>


uint32_t sequenceNumber = 0;
unsigned long lastSampleTime = 0;

void setup() {
  Serial.begin(SERIAL_BAUD_RATE);
  analogReadResolution(ADC_RESOLUTION_BITS);
  delay(1000);

  Serial.println("{\"status\":\"SignBridge firmware started\"}");

  if (!initializeSensors()) {
    Serial.println("{\"status\":\"sensors_not_ready\"}");
  }
}

void loop() {
  unsigned long currentTime = millis();

  if (currentTime - lastSampleTime >= SAMPLE_INTERVAL_MS) {
    lastSampleTime = currentTime;

    SensorPacket packet{};

    if (readSensorPacket(packet)) {
      packet.timestamp_ms = currentTime;
      packet.sequence = sequenceNumber++;

      sendSensorPacket(packet);
    }
  }
}