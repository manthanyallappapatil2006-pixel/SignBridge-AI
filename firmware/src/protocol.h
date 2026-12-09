#ifndef SIGNBRIDGE_PROTOCOL_H
#define SIGNBRIDGE_PROTOCOL_H

#include <Arduino.h>

struct SensorPacket {
  uint32_t timestamp_ms;
  uint32_t sequence;
  uint16_t flex_adc[5];
#ifndef SIGNBRIDGE_FLEX_ONLY
  int16_t mpu6050_raw[6];
#endif
};

void sendSensorPacket(const SensorPacket &packet);

#endif