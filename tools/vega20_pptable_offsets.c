/*
 * Print the byte offsets used by vbios_inspect/powerplay.py, straight from
 * the Linux amdgpu headers (MIT licensed, not vendored here):
 *
 *   B=https://raw.githubusercontent.com/torvalds/linux/v6.18/drivers/gpu/drm/amd
 *   curl -sSfLO $B/pm/powerplay/hwmgr/vega20_pptable.h
 *   curl -sSfLO $B/pm/powerplay/inc/smu11_driver_if.h
 *   gcc -I. -o offsets tools/vega20_pptable_offsets.c && ./offsets
 *
 * Re-run when moving to a newer kernel, and update OFF in powerplay.py if
 * anything changes.
 */
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
typedef uint8_t UCHAR; typedef uint16_t USHORT; typedef uint32_t ULONG;
struct atom_common_table_header { uint16_t structuresize; uint8_t format_revision; uint8_t content_revision; };
#include "smu11_driver_if.h"
#include "vega20_pptable.h"
#define O(f) printf("%s %zu\n", #f, offsetof(ATOM_Vega20_POWERPLAYTABLE, f))
#define P(f) printf("smc.%s %zu\n", #f, offsetof(ATOM_Vega20_POWERPLAYTABLE, smcPPTable) + offsetof(PPTable_t, f))
int main(void){
 O(ucTableRevision); O(usTableSize); O(ulGoldenPPID); O(ulGoldenRevision); O(usFormatID); O(ulPlatformCaps);
 O(ucThermalControllerType); O(usSmallPowerLimit1); O(usSmallPowerLimit2); O(usBoostPowerLimit);
 O(usODTurboPowerLimit); O(usODPowerSavePowerLimit); O(usSoftwareShutdownTemp);
 O(OverDrive8Table); printf("od8.ODSettingsMax %zu\n", offsetof(ATOM_Vega20_POWERPLAYTABLE, OverDrive8Table)+offsetof(ATOM_VEGA20_OVERDRIVE8_RECORD, ODSettingsMax));
 printf("od8.ODSettingsMin %zu\n", offsetof(ATOM_Vega20_POWERPLAYTABLE, OverDrive8Table)+offsetof(ATOM_VEGA20_OVERDRIVE8_RECORD, ODSettingsMin));
 O(smcPPTable);
 P(Version); P(SocketPowerLimitAc0); P(SocketPowerLimitDc); P(TdcLimitSoc); P(TdcLimitGfx); P(TedgeLimit); P(ThotspotLimit); P(ThbmLimit);
 P(FreqTableGfx); P(FreqTableUclk); P(PcieGenSpeed); P(PcieLaneCount); P(LclkFreq); P(FanMaximumRpm);
 printf("sizeof_pptable %zu\nsizeof_total %zu\n", sizeof(PPTable_t), sizeof(ATOM_Vega20_POWERPLAYTABLE));
 return 0; }
