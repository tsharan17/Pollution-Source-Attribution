/**
  ******************************************************************************
  * @file    bme68x_port.h
  * @brief   PolSo: glue between Bosch BME68x Sensor API and STM32 HAL (I2C)
  ******************************************************************************
  */
#ifndef BME68X_PORT_H
#define BME68X_PORT_H

#include "main.h"     /* STM32 HAL types (I2C_HandleTypeDef ...) */
#include "bme68x.h"   /* Bosch BME68x Sensor API                 */

/**
  * @brief  Connect a bme68x_dev to an STM32 I2C bus and initialise the sensor.
  * @param  dev    Bosch device structure to fill in
  * @param  hi2c   STM32 I2C handle (e.g. &hi2c1)
  * @param  addr7  7-bit I2C address of the sensor (0x76 or 0x77)
  * @retval BME68X_OK (0) on success, negative Bosch error code otherwise
  */
int8_t bme68x_port_init(struct bme68x_dev *dev, I2C_HandleTypeDef *hi2c, uint8_t addr7);

#endif /* BME68X_PORT_H */
