#include "config.h"
#include "protocol.h"
#include "sensors.h"
#include <Arduino.h>


uint32_t sequenceNumber = 0;
uint32_t lastSampleTime = 0;
uint32_t lastInitAttempt = 0;
uint8_t consecutiveSensorFailures = 0;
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
    if (static_cast<uint32_t>(currentTime - lastInitAttempt) >= SENSOR_RECOVERY_INTERVAL_MS) {
      lastInitAttempt = currentTime;
      sensorsReady = initializeSensors();
      consecutiveSensorFailures = 0;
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
      consecutiveSensorFailures = 0;
      packet.timestamp_ms = currentTime;
      packet.sequence = sequenceNumber;

      sendSensorPacket(packet);
      sequenceNumber++;
    } else {
      if (consecutiveSensorFailures < SENSOR_FAILURE_THRESHOLD) {
        consecutiveSensorFailures++;
      }
      if (consecutiveSensorFailures >= SENSOR_FAILURE_THRESHOLD) {
        consecutiveSensorFailures = 0;
        sensorsReady = false;
        Serial.println("{\"status\":\"sensors_not_ready\"}");
        lastInitAttempt = currentTime;
        sensorsReady = initializeSensors();
        if (sensorsReady) {
          lastSampleTime = currentTime;
        }
      }
    }
  }
}