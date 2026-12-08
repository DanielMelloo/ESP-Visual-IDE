export type VerificationStatus = "confirmed" | "inferred" | "unverified";

export interface Provenance {
  source: string;
  source_url?: string | null;
  version: string;
  verification_status: VerificationStatus;
  notes?: string | null;
}

export interface ElectricalLimits {
  logic_voltage_v: number;
  min_input_voltage_v: number;
  max_input_voltage_v: number;
  recommended_gpio_current_ma: number;
  absolute_max_gpio_current_ma: number;
  total_gpio_current_max_ma?: number | null;
  notes?: string | null;
}

export interface GpioSpec {
  gpio: number;
  name: string;
  aliases: string[];
  capabilities: string[];
  restrictions: string[];
  adc_channel?: string | null;
  dac_channel?: string | null;
  touch_channel?: string | null;
  rtc_gpio?: string | null;
  default_function?: string | null;
  notes?: string | null;
}

export interface PeripheralSummary {
  uart_count: number;
  spi_count: number;
  i2c_count: number;
  pwm_channels: number;
  adc_resolution_bits: number;
  dac_channels: number;
  touch_channels: number;
  wifi: boolean;
  bluetooth: boolean;
}

export interface McuDefinition {
  schema_version: string;
  id: string;
  family: string;
  model: string;
  manufacturer: string;
  architecture: string;
  clock_mhz: number;
  flash_mb: number;
  sram_kb: number;
  electrical_limits: ElectricalLimits;
  peripherals: PeripheralSummary;
  gpios: GpioSpec[];
  provenance: Provenance;
}

export interface PhysicalPin {
  physical_pin: number;
  side: "left" | "right" | "top" | "bottom";
  position: number;
  label: string;
  kind: "gpio" | "power" | "gnd" | "en" | "nc";
  gpio?: number | null;
  voltage_v?: number | null;
  notes?: string | null;
}

export interface OnboardComponent {
  id: string;
  name: string;
  kind: string;
  gpio?: number | null;
  active_low: boolean;
  notes?: string | null;
}

export interface PowerCircuit {
  usb_voltage_v: number;
  vin_min_v: number;
  vin_max_v: number;
  regulator: string;
  logic_voltage_v: number;
  max_3v3_output_ma?: number | null;
  notes?: string | null;
}

export interface FrameworkSupport {
  framework: string;
  platformio_platform: string;
  platformio_board: string;
  supported: boolean;
}

export interface BoardDefinition {
  schema_version: string;
  id: string;
  manufacturer: string;
  model: string;
  revision: string;
  mcu_id: string;
  pin_count: number;
  description: string;
  pins: PhysicalPin[];
  onboard_components: OnboardComponent[];
  reserved_gpios: number[];
  power_circuit: PowerCircuit;
  frameworks: FrameworkSupport[];
  pinout_notes: string[];
  provenance: Provenance;
}

export type GpioMode =
  | "unassigned"
  | "digital_in"
  | "digital_out"
  | "pwm"
  | "adc"
  | "dac"
  | "i2c_sda"
  | "i2c_scl"
  | "spi_mosi"
  | "spi_miso"
  | "spi_sck"
  | "spi_cs"
  | "uart_tx"
  | "uart_rx"
  | "touch"
  | "interrupt";

export type PullMode = "none" | "pull_up" | "pull_down";
export type InitialState = "low" | "high" | "floating";

export interface GpioConfig {
  gpio: number;
  alias: string;
  mode: GpioMode;
  initial_state: InitialState;
  pull: PullMode;
  pwm_frequency_hz?: number | null;
  pwm_resolution_bits?: number | null;
  component_ids: string[];
  block_ids: string[];
  schematic_ref?: string | null;
  notes: string;
}

export type PortKind = "exec" | "data" | "gpio_ref" | "component_ref";
export type DataType = "int" | "float" | "bool" | "string" | "any";
export type BlockCategory =
  | "entry"
  | "gpio"
  | "logic"
  | "data"
  | "time"
  | "communication"
  | "hardware"
  | "modules";

export interface PortDefinition {
  id: string;
  label: string;
  direction: "input" | "output";
  kind: PortKind;
  data_type?: DataType | null;
  required: boolean;
  multiple: boolean;
}

export interface PropertyDefinition {
  key: string;
  label: string;
  kind: "string" | "number" | "boolean" | "select" | "gpio" | "variable";
  default?: unknown;
  required: boolean;
  options: Array<{ value: string; label: string }>;
  min_value?: number | null;
  max_value?: number | null;
  help_text?: string | null;
}

export interface BlockDefinition {
  type: string;
  title: string;
  category: BlockCategory;
  description: string;
  singleton_in_graph: boolean;
  allowed_graphs: string[];
  isr_safe: boolean;
  required_gpio_capability?: string | null;
  ports: PortDefinition[];
  properties: PropertyDefinition[];
}

export interface BlockNode {
  id: string;
  type: string;
  label?: string | null;
  properties: Record<string, unknown>;
  position: { x: number; y: number };
  comment: string;
}

export interface GraphEdge {
  id: string;
  source_node: string;
  source_port: string;
  target_node: string;
  target_port: string;
  kind: PortKind;
}

export interface GraphContainer {
  id: string;
  name: string;
  kind: "setup" | "loop" | "event" | "interrupt" | "timer" | "function";
  nodes: BlockNode[];
  edges: GraphEdge[];
}

export interface ProjectVariable {
  id: string;
  name: string;
  data_type: DataType;
  initial_value: unknown;
  is_const: boolean;
  notes: string;
}

export interface ProjectFeatures {
  wifi_enabled: boolean;
  bluetooth_enabled: boolean;
  serial_console_enabled: boolean;
}

export interface ProjectMetadata {
  name: string;
  description: string;
  author: string;
  created_at: string;
  updated_at: string;
}

export interface ProjectBoardRef {
  board_id: string;
  mcu_id: string;
  package_id: string;
  framework: string;
}

export interface ProjectGraphs {
  setup: GraphContainer;
  loop: GraphContainer;
  events: GraphContainer[];
  interrupts: GraphContainer[];
  timers: GraphContainer[];
  functions: GraphContainer[];
}

export interface TerminalSpec {
  id: string;
  label: string;
  kind: string;
  polarity?: string | null;
  required: boolean;
}

export interface ComponentElectricalLimits {
  min_voltage_v?: number | null;
  max_voltage_v?: number | null;
  nominal_voltage_v?: number | null;
  typical_current_ma?: number | null;
  max_current_ma?: number | null;
  resistance_ohms?: number | null;
  requires_current_limiting_resistor: boolean;
  requires_pull_resistor?: string | null;
}

export interface ComponentDefinition {
  schema_version: string;
  id: string;
  name: string;
  manufacturer: string;
  model: string;
  category: string;
  symbol: string;
  description: string;
  terminals: TerminalSpec[];
  electrical_limits: ComponentElectricalLimits;
  wiring_notes: string[];
  required_libraries: string[];
  provenance: Provenance;
}

export interface ProjectComponentInstance {
  id: string;
  component_id: string;
  name: string;
  gpio_bindings: Record<string, number>;
  notes: string;
}

export interface SchematicNode {
  id: string;
  kind: "board" | "component" | "power_rail" | "gnd_rail";
  label: string;
  component_instance_id?: string | null;
  voltage_v?: number | null;
  position: { x: number; y: number };
}

export interface SchematicWire {
  id: string;
  from_node: string;
  from_terminal: string;
  to_node: string;
  to_terminal: string;
  wire_kind: "signal" | "power" | "gnd" | string;
  net_label: string;
  physical_verified: boolean;
  notes: string;
}

export interface SchematicModel {
  nodes: SchematicNode[];
  wires: SchematicWire[];
}

export interface ProjectModel {
  schema_version: string;
  metadata: ProjectMetadata;
  board: ProjectBoardRef;
  features: ProjectFeatures;
  gpios: Record<string, GpioConfig>;
  variables: ProjectVariable[];
  components: ProjectComponentInstance[];
  modules: string[];
  graphs: ProjectGraphs;
  schematic: SchematicModel;
}

export interface ProjectTreeNode {
  id: string;
  label: string;
  kind: string;
  subtitle?: string | null;
  badge?: string | null;
  severity?: "error" | "warning" | "info" | null;
  target_id?: string | null;
  children: ProjectTreeNode[];
}

export interface Diagnostic {
  code: string;
  severity: "error" | "warning" | "info";
  message: string;
  suggestion?: string | null;
  gpio?: number | null;
  graph_id?: string | null;
  node_id?: string | null;
  edge_id?: string | null;
  target_kind: string;
  target_id?: string | null;
}

export interface ValidationReport {
  valid: boolean;
  error_count: number;
  warning_count: number;
  info_count: number;
  diagnostics: Diagnostic[];
}

export interface WorkspaceSnapshot {
  project: ProjectModel;
  board: BoardDefinition | null;
  mcu: McuDefinition | null;
  tree: ProjectTreeNode;
  validation: ValidationReport;
  project_file_path?: string | null;
  packages_count: number;
}

export interface LoadedPackage {
  manifest: {
    id: string;
    name: string;
    version: string;
    kind: string;
    author: string;
    description: string;
  };
  trust_level: "builtin" | "verified" | "untrusted";
  source_path: string;
  loaded_mcus: string[];
  loaded_boards: string[];
  loaded_components: string[];
  loaded_adapters?: string[];
  warnings: string[];
}

export type CenterTab = "pinout" | "matrix" | "blocks" | "schematic" | "cpp";

export interface GeneratedFile {
  path: string;
  content: string;
  source_block_map: Record<string, string>;
}

export interface CodegenResult {
  files: GeneratedFile[];
  warnings: string[];
}

export interface CodegenPreviewResponse {
  valid: boolean;
  validation: ValidationReport;
  ir: Record<string, unknown>;
  codegen: CodegenResult;
}

export interface PlatformIOStatus {
  available: boolean;
  executable?: string | null;
  version?: string | null;
  install_hint: string;
}

export interface SerialPortInfo {
  port: string;
  description: string;
  hwid: string;
}

export interface BuildEnvironmentResponse {
  platformio: PlatformIOStatus;
  ports: SerialPortInfo[];
}

export interface CompilerDiagnostic {
  file: string;
  line: number;
  column: number;
  severity: string;
  message: string;
  source_block?: string | null;
}

export interface BuildResult {
  action: string;
  success: boolean;
  exit_code: number;
  command: string[];
  build_dir: string;
  stdout: string;
  stderr: string;
  duration_ms: number;
  diagnostics: CompilerDiagnostic[];
}

export interface BuildJobStatus {
  job_id: number;
  status: "idle" | "running" | "success" | "failed" | "blocked" | "cancelled";
  action: "compile" | "upload" | string;
  stage: string;
  progress_pct: number;
  exit_code?: number | null;
  command: string[];
  build_dir: string;
  elapsed_ms: number;
  error_summary?: string | null;
  memory_summary: string[];
  lines: string[];
  diagnostics: CompilerDiagnostic[];
}

export interface SerialLogLine {
  id: number;
  timestamp: string;
  direction: "rx" | "tx" | "system";
  text: string;
}

export interface SerialStatus {
  connected: boolean;
  port?: string | null;
  baud_rate: number;
  backend?: string | null;
  error?: string | null;
  lines: SerialLogLine[];
}

export interface EspImportReport {
  source_path: string;
  source_format: string;
  project_name: string;
  detected_board_id: string;
  detected_mcu_id: string;
  detected_framework: string;
  detected_pins: number[];
  detected_variables: string[];
  detected_functions?: string[];
  source_files_scanned?: string[];
  setup_blocks_count: number;
  loop_blocks_count: number;
  unmapped_lines: string[];
  warnings: string[];
}

export interface ImportEspResponse {
  workspace: WorkspaceSnapshot;
  report: EspImportReport;
}

export type SelectionTarget =
  | { kind: "project" }
  | { kind: "board" }
  | { kind: "mcu" }
  | { kind: "gpio"; gpio: number }
  | { kind: "block"; graphId: string; nodeId: string }
  | { kind: "variable"; variableId: string }
  | { kind: "component"; instanceId: string }
  | { kind: "wire"; wireId: string };
