/* Host stand-ins for the few STM32 HAL items polso_app.c uses (parity test only). */
#pragma once
#include <stdint.h>
#include <stdio.h>
typedef struct { volatile uint32_t DEMCR; } CoreDebug_t; extern CoreDebug_t host_coredebug;
typedef struct { volatile uint32_t CYCCNT, CTRL; } DWT_t; extern DWT_t host_dwt;
#define CoreDebug (&host_coredebug)
#define DWT (&host_dwt)
#define CoreDebug_DEMCR_TRCENA_Msk 1u
#define DWT_CTRL_CYCCNTENA_Msk 1u
extern uint32_t SystemCoreClock;
typedef enum { HAL_OK = 0, HAL_ERROR = 1 } HAL_StatusTypeDef;
typedef struct { uint32_t TypeErase, Banks, Page, NbPages; } FLASH_EraseInitTypeDef;
#define FLASH_TYPEERASE_PAGES 0u
#define FLASH_BANK_1 1u
#define FLASH_BANK_2 2u
#define FLASH_FLAG_ALL_ERRORS 0u
#define FLASH_TYPEPROGRAM_DOUBLEWORD 0u
#define __HAL_FLASH_CLEAR_FLAG(x) ((void)0)
static inline HAL_StatusTypeDef HAL_FLASH_Unlock(void) { return HAL_OK; }
static inline HAL_StatusTypeDef HAL_FLASH_Lock(void) { return HAL_OK; }
static inline HAL_StatusTypeDef HAL_FLASHEx_Erase(FLASH_EraseInitTypeDef *e, uint32_t *p) { (void)e; (void)p; return HAL_OK; }
static inline HAL_StatusTypeDef HAL_FLASH_Program(uint32_t t, uintptr_t a, uint64_t d) { (void)t; (void)a; (void)d; return HAL_OK; }
extern uint8_t host_flash[4096];
#define APP_FLASH_ADDR ((uintptr_t)host_flash)
typedef struct { volatile uint32_t RDR; } USART_t;
typedef struct { USART_t *Instance; } UART_HandleTypeDef;
extern UART_HandleTypeDef hcom_uart[1];
#define COM1 0
#define UART_FLAG_ORE 1u
#define UART_FLAG_RXNE 2u
#define __HAL_UART_GET_FLAG(u, f) (0)
#define __HAL_UART_CLEAR_OREFLAG(u) ((void)0)
