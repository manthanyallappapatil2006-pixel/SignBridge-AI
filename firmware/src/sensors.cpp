#include "sensors.h"
#include "config.h"
#ifndef SIGNBRIDGE_FLEX_ONLY
#include <Wire.h>
#endif

namespace {

#ifndef SIGNBRIDGE_SIM_MODE
const uint8_t FLEX_SENSOR_PINS[FLEX_SENSOR_COUNT] = {
    FLEX_THUMB_PIN,
    FLEX_INDEX_PIN,
    FLEX_MIDDLE_PIN,
    FLEX_RING_PIN,
    FLEX_LITTLE_PIN,
};

#ifndef SIGNBRIDGE_FLEX_ONLY
const uint8_t MPU6050_WHO_AM_I = 0x75;
const uint8_t MPU6050_PWR_MGMT_1 = 0x6B;
const uint8_t MPU6050_GYRO_CONFIG = 0x1B;
const uint8_t MPU6050_ACCEL_CONFIG = 0x1C;
const uint8_t MPU6050_ACCEL_XOUT_H = 0x3B;

void resetI2CBus() {
  Wire.end();
  pinMode(MPU6050_SDA_PIN, INPUT_PULLUP);
  pinMode(MPU6050_SCL_PIN, INPUT_PULLUP);
  delayMicroseconds(10);

  pinMode(MPU6050_SCL_PIN, OUTPUT_OPEN_DRAIN);
  for (uint8_t pulse = 0; pulse < 9; pulse++) {
    digitalWrite(MPU6050_SCL_PIN, LOW);
    delayMicroseconds(5);
    digitalWrite(MPU6050_SCL_PIN, HIGH);
    delayMicroseconds(5);
  }
  pinMode(MPU6050_SCL_PIN, INPUT_PULLUP);
  pinMode(MPU6050_SDA_PIN, INPUT_PULLUP);
  delay(1);
}

bool writeRegister(uint8_t reg, uint8_t value) {
  Wire.beginTransmission(MPU6050_ADDRESS);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

bool readRegisters(uint8_t startReg, uint8_t *buffer, size_t length) {
  Wire.beginTransmission(MPU6050_ADDRESS);
  Wire.write(startReg);
  if (Wire.endTransmission(false) != 0) {
    return false;
  }

  const size_t received = Wire.requestFrom(
      static_cast<uint16_t>(MPU6050_ADDRESS), length, static_cast<bool>(true));
  if (received != length) {
    return false;
  }

  for (size_t index = 0; index < length; index++) {
    const int value = Wire.read();
    if (value < 0) {
      return false;
    }
    buffer[index] = static_cast<uint8_t>(value);
  }
  return true;
}

bool readRegister(uint8_t reg, uint8_t &value) {
  return readRegisters(reg, &value, 1);
}

int16_t decodeSignedWord(const uint8_t *bytes) {
  const uint16_t raw = (static_cast<uint16_t>(bytes[0]) << 8) | bytes[1];
  return static_cast<int16_t>(raw);
}
#endif
#endif

} // namespace

bool initializeSensors() {
#ifdef SIGNBRIDGE_SIM_MODE
  return true;
#else
  analogReadResolution(ADC_RESOLUTION_BITS);
  analogSetAttenuation(ADC_ATTENUATION);
  for (uint8_t pin : FLEX_SENSOR_PINS) {
    pinMode(pin, INPUT);
  }

#ifdef SIGNBRIDGE_FLEX_ONLY
  return true;
#else
  resetI2CBus();
  if (!Wire.begin(MPU6050_SDA_PIN, MPU6050_SCL_PIN)) {
    return false;
  }
  Wire.setClock(I2C_CLOCK_HZ);
  Wire.setTimeOut(I2C_TIMEOUT_MS);

  uint8_t whoAmI = 0;
  if (!readRegister(MPU6050_WHO_AM_I, whoAmI) || whoAmI != MPU6050_ADDRESS) {
    return false;
  }

  if (!writeRegister(MPU6050_PWR_MGMT_1, 0x00)) {
    return false;
  }
  delay(100);

  if (!writeRegister(MPU6050_ACCEL_CONFIG, 0x00) ||
      !writeRegister(MPU6050_GYRO_CONFIG, 0x00)) {
    return false;
  }

  uint8_t accelConfig = 0xFF;
  uint8_t gyroConfig = 0xFF;
  return readRegister(MPU6050_ACCEL_CONFIG, accelConfig) && accelConfig == 0x00 &&
         readRegister(MPU6050_GYRO_CONFIG, gyroConfig) && gyroConfig == 0x00;
#endif
#endif
}

bool readSensorPacket(SensorPacket &packet) {
#ifdef SIGNBRIDGE_SIM_MODE
  const int32_t sample = static_cast<int32_t>(millis() / SAMPLE_INTERVAL_MS);
  for (uint8_t index = 0; index < FLEX_SENSOR_COUNT; index++) {
    packet.flex_adc[index] = static_cast<uint16_t>(
        1200 + ((sample + index * 31) % 600));
  }
  packet.mpu6050_raw[0] = static_cast<int16_t>((sample % 81) - 40);
  packet.mpu6050_raw[1] = static_cast<int16_t>((sample % 61) - 30);
  packet.mpu6050_raw[2] = 16384;
  packet.mpu6050_raw[3] = static_cast<int16_t>((sample % 21) - 10);
  packet.mpu6050_raw[4] = static_cast<int16_t>((sample % 17) - 8);
  packet.mpu6050_raw[5] = 0;
  return true;
#else
  for (uint8_t index = 0; index < FLEX_SENSOR_COUNT; index++) {
    const int reading = analogRead(FLEX_SENSOR_PINS[index]);
    if (reading < 0 || reading > 4095) {
      return false;
    }
    packet.flex_adc[index] = static_cast<uint16_t>(reading);
  }

#ifndef SIGNBRIDGE_FLEX_ONLY
  uint8_t imuBytes[14] = {};
  if (!readRegisters(MPU6050_ACCEL_XOUT_H, imuBytes, sizeof(imuBytes))) {
    return false;
  }

  for (uint8_t axis = 0; axis < 3; axis++) {
    packet.mpu6050_raw[axis] = decodeSignedWord(&imuBytes[axis * 2]);
    packet.mpu6050_raw[axis + 3] = decodeSignedWord(&imuBytes[8 + axis * 2]);
  }
#endif
  return true;
#endif
}