#include "config.h"
#include "protocol.h"
#include "sensors.h"
#include <Arduino.h>


uint32_t sequenceNumber = 0;
uint32_t lastSampleTime = 0;
uint32_t lastInitAttempt = 0;
bool sensorsReady = false;

void setup() {
  Serial.begin(SERIAL_BAUD_RATE);
  analogReadResolution(ADC_RESOLUTION_BITS);
  delay(1000);

  Serial.println("{\"status\":\"SignBridge firmware started\"}");
#ifdef SIGNBRIDGE_SIM_MODE
  Serial.println("{\"status\":\"[SIMULATION MODE] synthetic sensor data\"}");
#endif

  sensorsReady = initializeSensors();
  lastSampleTime = millis();
  lastInitAttempt = lastSampleTime;
  if (!sensorsReady) {
    Serial.println("{\"status\":\"sensors_not_ready\"}");
  }
}

void loop() {
  const uint32_t currentTime = millis();

  if (!sensorsReady) {
    if (static_cast<uint32_t>(currentTime - lastInitAttempt) >= SENSOR_RETRY_INTERVAL_MS) {
      lastInitAttempt = currentTime;
      sensorsReady = initializeSensors();
      if (!sensorsReady) {
        Serial.println("{\"status\":\"sensors_not_ready\"}");
      } else {
        lastSampleTime = currentTime;
      }
    }
    return;
  }

  if (static_cast<uint32_t>(currentTime - lastSampleTime) >= SAMPLE_INTERVAL_MS) {
    lastSampleTime += SAMPLE_INTERVAL_MS;
    if (static_cast<uint32_t>(currentTime - lastSampleTime) >= SAMPLE_INTERVAL_MS) {
      lastSampleTime = currentTime;
    }

    SensorPacket packet{};

    if (readSensorPacket(packet)) {
      packet.timestamp_ms = currentTime;
      packet.sequence = sequenceNumber;

      sendSensorPacket(packet);
      sequenceNumber++;
    }
  }
}