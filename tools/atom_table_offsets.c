/*
 * Print the AtomBIOS layout used by vbios_inspect/atomtables.py, straight
 * from the Linux amdgpu header (MIT licensed, not vendored here):
 *
 *   B=https://raw.githubusercontent.com/torvalds/linux/v6.18/drivers/gpu/drm/amd
 *   curl -sSfLO $B/include/atomfirmware.h
 *   curl -sSfLO $B/include/atomfirmwareid.h
 *   gcc -I. -o atom_offsets tools/atom_table_offsets.c && ./atom_offsets
 *
 * The name lists below were extracted from the same header; each name must
 * exist (or this fails to compile) and is printed with its offsetof()/2
 * index, so a reordered or renamed field shows up as a changed index.
 * Re-run when moving to a newer kernel and update atomtables.py.
 */
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#define __counted_by(member) /* kernel annotation; layout-neutral */
#include "atomfirmware.h"

#define DATA_TABLES X(utilitypipeline) X(multimedia_info) X(smc_dpm_info) X(sw_datatable3) X(firmwareinfo) X(sw_datatable5) X(lcd_info) X(sw_datatable7) X(smu_info) X(sw_datatable9) X(sw_datatable10) X(vram_usagebyfirmware) X(gpio_pin_lut) X(sw_datatable13) X(gfx_info) X(powerplayinfo) X(sw_datatable16) X(sw_datatable17) X(sw_datatable18) X(sw_datatable19) X(sw_datatable20) X(sw_datatable21) X(displayobjectinfo) X(indirectioaccess) X(umc_info) X(sw_datatable25) X(sw_datatable26) X(dce_info) X(vram_info) X(sw_datatable29) X(integratedsysteminfo) X(asic_profiling_info) X(voltageobject_info) X(sw_datatable33) X(sw_datatable34)
#define COMMAND_TABLES X(asic_init) X(cmd_function1) X(cmd_function2) X(cmd_function3) X(digxencodercontrol) X(cmd_function5) X(cmd_function6) X(cmd_function7) X(cmd_function8) X(cmd_function9) X(setengineclock) X(setmemoryclock) X(setpixelclock) X(enabledisppowergating) X(cmd_function14) X(cmd_function15) X(cmd_function16) X(cmd_function17) X(cmd_function18) X(cmd_function19) X(cmd_function20) X(cmd_function21) X(cmd_function22) X(cmd_function23) X(cmd_function24) X(cmd_function25) X(cmd_function26) X(cmd_function27) X(cmd_function28) X(cmd_function29) X(cmd_function30) X(cmd_function31) X(cmd_function32) X(cmd_function33) X(blankcrtc) X(enablecrtc) X(cmd_function36) X(cmd_function37) X(cmd_function38) X(cmd_function39) X(cmd_function40) X(getsmuclockinfo) X(selectcrtc_source) X(cmd_function43) X(cmd_function44) X(cmd_function45) X(setdceclock) X(getmemoryclock) X(getengineclock) X(setcrtc_usingdtdtiming) X(externalencodercontrol) X(cmd_function51) X(cmd_function52) X(cmd_function53) X(processi2cchanneltransaction) X(cmd_function55) X(cmd_function56) X(cmd_function57) X(cmd_function58) X(cmd_function59) X(computegpuclockparam) X(cmd_function61) X(cmd_function62) X(dynamicmemorysettings) X(memorytraining) X(cmd_function65) X(cmd_function66) X(setvoltage) X(cmd_function68) X(readefusevalue) X(cmd_function70) X(cmd_function71) X(cmd_function72) X(cmd_function73) X(cmd_function74) X(cmd_function75) X(dig1transmittercontrol) X(cmd_function77) X(processauxchanneltransaction) X(cmd_function79) X(getvoltageinfo)

#define F(s, f) printf("%s.%s %zu\n", #s, #f, offsetof(struct s, f))
int main(void) {
#define X(n) printf("data %zu %s\n", offsetof(struct atom_master_list_of_data_tables_v2_1, n) / 2, #n);
  DATA_TABLES
#undef X
#define X(n) printf("command %zu %s\n", offsetof(struct atom_master_list_of_command_functions_v2_1, n) / 2, #n);
  COMMAND_TABLES
#undef X
  printf("sizeof data_list %zu\nsizeof command_list %zu\n",
         sizeof(struct atom_master_list_of_data_tables_v2_1),
         sizeof(struct atom_master_list_of_command_functions_v2_1));
  F(atom_rom_header_v2_2, crc_block_offset); F(atom_rom_header_v2_2, vbios_bootupmessageoffset);
  F(atom_rom_header_v2_2, configfilenameoffset); F(atom_rom_header_v2_2, masterhwfunction_offset);
  F(atom_rom_header_v2_2, masterdatatable_offset); F(atom_rom_header_v2_2, pspdirtableoffset);
  printf("sizeof atom_rom_header_v2_2 %zu\n", sizeof(struct atom_rom_header_v2_2));
#define FW(v) F(v, firmware_revision); F(v, bootup_sclk_in10khz); F(v, bootup_mclk_in10khz); \
  F(v, firmware_capability); F(v, bootup_vddc_mv); F(v, bootup_vddci_mv); F(v, bootup_mvddc_mv); \
  F(v, bootup_vddgfx_mv); F(v, mem_module_id); F(v, coolingsolution_id)
  FW(atom_firmware_info_v3_1); FW(atom_firmware_info_v3_2); FW(atom_firmware_info_v3_3); FW(atom_firmware_info_v3_4);
  printf("cap FIRMWARE_POSTED 0x%x\ncap GPU_VIRTUALIZATION 0x%x\ncap WMI_SUPPORT 0x%x\ncap HWEMU_ENABLE 0x%x\n"
         "cap HWEMU_UMC_CFG 0x%x\ncap SRAM_ECC 0x%x\ncap ENABLE_2STAGE_BIST_TRAINING 0x%x\n"
         "cap ENABLE_2ND_USB20PORT 0x%x\ncap DYNAMIC_BOOT_CFG_ENABLE 0x%x\n",
         ATOM_FIRMWARE_CAP_FIRMWARE_POSTED, ATOM_FIRMWARE_CAP_GPU_VIRTUALIZATION, ATOM_FIRMWARE_CAP_WMI_SUPPORT,
         ATOM_FIRMWARE_CAP_HWEMU_ENABLE, ATOM_FIRMWARE_CAP_HWEMU_UMC_CFG, ATOM_FIRMWARE_CAP_SRAM_ECC,
         ATOM_FIRMWARE_CAP_ENABLE_2STAGE_BIST_TRAINING, ATOM_FIRMWARE_CAP_ENABLE_2ND_USB20PORT,
         ATOM_FIRMWARE_CAP_DYNAMIC_BOOT_CFG_ENABLE);
  return 0;
}
