#ifndef SIGNBRIDGE_SENSORS_H
#define SIGNBRIDGE_SENSORS_H

#include "protocol.h"

bool initializeSensors();
bool readSensorPacket(SensorPacket &packet);

#endif