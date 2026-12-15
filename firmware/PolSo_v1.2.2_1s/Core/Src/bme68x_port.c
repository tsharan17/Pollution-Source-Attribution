/**
  ******************************************************************************
  * @file    bme68x_port.c
  * @brief   PolSo: glue between Bosch BME68x Sensor API and STM32 HAL (I2C)
  *
  * The Bosch driver does not know anything about STM32. It only needs three
  * functions from us: "read registers", "write registers" and "wait N us".
  * This file provides them using the STM32 HAL I2C driver.
  ******************************************************************************
  */
#include "bme68x_port.h"

#define BME68X_PORT_I2C_TIMEOUT_MS   100U

/* Everything the read/write functions need to reach the sensor */
typedef struct
{
  I2C_HandleTypeDef *hi2c;
  uint16_t           addr8;   /* 8-bit HAL address = 7-bit address << 1 */
} bme68x_port_ctx_t;

static bme68x_port_ctx_t port_ctx;

/* Read 'length' bytes starting at register 'reg_addr' */
static BME68X_INTF_RET_TYPE port_i2c_read(uint8_t reg_addr, uint8_t *reg_data,
                                          uint32_t length, void *intf_ptr)
{
  bme68x_port_ctx_t *ctx = (bme68x_port_ctx_t *)intf_ptr;

  if (HAL_I2C_Mem_Read(ctx->hi2c, ctx->addr8, reg_addr, I2C_MEMADD_SIZE_8BIT,
                       reg_data, (uint16_t)length, BME68X_PORT_I2C_TIMEOUT_MS) != HAL_OK)
  {
    return (BME68X_INTF_RET_TYPE)-1;
  }
  return BME68X_INTF_RET_SUCCESS;
}

/* Write: first register address, then the bytes Bosch prepared.
   (In I2C mode Bosch passes "data, reg, data, reg, data..." after the
   first register, so we just send everything as one transfer.) */
static BME68X_INTF_RET_TYPE port_i2c_write(uint8_t reg_addr, const uint8_t *reg_data,
                                           uint32_t length, void *intf_ptr)
{
  bme68x_port_ctx_t *ctx = (bme68x_port_ctx_t *)intf_ptr;

  if (HAL_I2C_Mem_Write(ctx->hi2c, ctx->addr8, reg_addr, I2C_MEMADD_SIZE_8BIT,
                        (uint8_t *)reg_data, (uint16_t)length,
                        BME68X_PORT_I2C_TIMEOUT_MS) != HAL_OK)
  {
    return (BME68X_INTF_RET_TYPE)-1;
  }
  return BME68X_INTF_RET_SUCCESS;
}

/* Wait at least 'period' microseconds (rounded up to whole milliseconds,
   which is fine: the Bosch driver only needs "at least this long") */
static void port_delay_us(uint32_t period, void *intf_ptr)
{
  (void)intf_ptr;
  uint32_t ms = (period + 999U) / 1000U;
  if (ms > 0U)
  {
    HAL_Delay(ms);
  }
}

int8_t bme68x_port_init(struct bme68x_dev *dev, I2C_HandleTypeDef *hi2c, uint8_t addr7)
{
  port_ctx.hi2c  = hi2c;
  port_ctx.addr8 = (uint16_t)(addr7 << 1);

  dev->intf     = BME68X_I2C_INTF;
  dev->intf_ptr = &port_ctx;
  dev->read     = port_i2c_read;
  dev->write    = port_i2c_write;
  dev->delay_us = port_delay_us;
  dev->amb_temp = 25;   /* rough room temperature, used for heater maths */

  /* Bosch init: soft-reset, read chip ID, read factory calibration */
  return bme68x_init(dev);
}
