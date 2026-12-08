import React, { useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  CircuitBoard,
  Cpu,
  Folder,
  GitBranch,
  Layers,
  Microchip,
  PanelLeftClose,
  PanelLeftOpen,
  Play,
  RefreshCw,
  Search,
  Timer,
  Variable,
  Zap,
  Blocks,
  Box,
} from "lucide-react";
import type { ProjectTreeNode, SelectionTarget } from "../types/ide";

interface ProjectTreeProps {
  tree: ProjectTreeNode;
  selection: SelectionTarget;
  activeGraphId: string;
  collapsed: boolean;
  onToggleCollapse: () => void;
  onSelect: (target: SelectionTarget) => void;
  onOpenGraph: (graphId: string) => void;
  onOpenSchematic: (componentInstanceId?: string) => void;
  onNotifySection?: (message: string) => void;
}

function getNodeIcon(kind: string): React.ReactNode {
  switch (kind) {
    case "project":
      return <Folder size={14} />;
    case "board":
      return <CircuitBoard size={14} />;
    case "mcu":
      return <Microchip size={14} />;
    case "gpio_group":
    case "gpio":
      return <Cpu size={14} />;
    case "component_group":
    case "component":
      return <Box size={14} />;
    case "graph_setup":
      return <Play size={14} />;
    case "graph_loop":
      return <RefreshCw size={14} />;
    case "variable_group":
    case "variable":
      return <Variable size={14} />;
    case "event_group":
    case "graph_event":
    case "interrupt_group":
    case "graph_interrupt":
      return <Zap size={14} />;
    case "timer_group":
    case "graph_timer":
      return <Timer size={14} />;
    case "function_group":
    case "graph_function":
      return <GitBranch size={14} />;
    case "module_group":
      return <Blocks size={14} />;
    case "schematic":
      return <Layers size={14} />;
    default:
      return <Folder size={14} />;
  }
}

function filterTree(node: ProjectTreeNode, query: string): ProjectTreeNode | null {
  if (!query) return node;
  const q = query.toLowerCase();
  const selfMatch =
    node.label.toLowerCase().includes(q) ||
    (node.subtitle?.toLowerCase().includes(q) ?? false);
  const matchedChildren = node.children
    .map((child) => filterTree(child, query))
    .filter((c): c is ProjectTreeNode => c !== null);

  if (selfMatch || matchedChildren.length > 0) {
    return { ...node, children: matchedChildren };
  }
  return null;
}

export const ProjectTree: React.FC<ProjectTreeProps> = ({
  tree,
  selection,
  activeGraphId,
  collapsed,
  onToggleCollapse,
  onSelect,
  onOpenGraph,
  onOpenSchematic,
  onNotifySection,
}) => {
  const [search, setSearch] = useState("");
  const [expanded, setExpanded] = useState<Record<string, boolean>>({
    "project:root": true,
    "section:gpios": true,
    "section:components": true,
    "section:variables": true,
    "section:functions": true,
  });

  const filteredTree = useMemo(() => filterTree(tree, search.trim()), [tree, search]);

  const toggleExpand = (id: string) => {
    setExpanded((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const isSelected = (node: ProjectTreeNode): boolean => {
    if (node.kind === "project" && selection.kind === "project") return true;
    if (node.kind === "board" && selection.kind === "board") return true;
    if (node.kind === "mcu" && selection.kind === "mcu") return true;
    if (
      node.kind === "gpio" &&
      selection.kind === "gpio" &&
      Number(node.target_id) === selection.gpio
    ) {
      return true;
    }
    if (
      node.kind === "variable" &&
      selection.kind === "variable" &&
      node.target_id === selection.variableId
    ) {
      return true;
    }
    if (
      node.kind === "component" &&
      selection.kind === "component" &&
      node.target_id === selection.instanceId
    ) {
      return true;
    }
    if (node.kind.startsWith("graph_") && node.target_id === activeGraphId) {
      return true;
    }
    return false;
  };

  const handleClick = (node: ProjectTreeNode) => {
    if (node.kind === "project") {
      onSelect({ kind: "project" });
      return;
    }
    if (node.kind === "board") {
      onSelect({ kind: "board" });
      return;
    }
    if (node.kind === "mcu") {
      onSelect({ kind: "mcu" });
      return;
    }
    if (node.kind === "gpio" && node.target_id !== null && node.target_id !== undefined) {
      onSelect({ kind: "gpio", gpio: Number(node.target_id) });
      return;
    }
    if (node.kind === "variable" && node.target_id) {
      onSelect({ kind: "variable", variableId: node.target_id });
      return;
    }
    if (node.kind === "component" && node.target_id) {
      onOpenSchematic(node.target_id);
      return;
    }
    if (node.kind === "schematic") {
      onOpenSchematic();
      return;
    }
    if (node.kind.startsWith("graph_") && node.target_id) {
      onOpenGraph(node.target_id);
      return;
    }
    if (node.children.length > 0) {
      toggleExpand(node.id);
      return;
    }
    if (onNotifySection) {
      onNotifySection(`Seção '${node.label}' preparada na arquitetura para próximas fases do roadmap.`);
    }
  };

  const renderNode = (node: ProjectTreeNode, depth: number) => {
    const hasChildren = node.children.length > 0;
    const isOpen = Boolean(search.trim()) || Boolean(expanded[node.id]);
    const active = isSelected(node);

    return (
      <div key={node.id}>
        <div
          className={`tree-row ${active ? "selected" : ""}`}
          style={{ paddingLeft: `${8 + depth * 14}px` }}
          onClick={() => handleClick(node)}
        >
          <span
            className="tree-chevron"
            onClick={(e) => {
              if (hasChildren) {
                e.stopPropagation();
                toggleExpand(node.id);
              }
            }}
          >
            {hasChildren ? (
              isOpen ? (
                <ChevronDown size={13} />
              ) : (
                <ChevronRight size={13} />
              )
            ) : (
              <span style={{ width: 13, display: "inline-block" }} />
            )}
          </span>

          <span className={`tree-icon kind-${node.kind}`}>{getNodeIcon(node.kind)}</span>

          <div className="tree-text">
            <span className="tree-label">{node.label}</span>
            {node.subtitle && <span className="tree-subtitle">{node.subtitle}</span>}
          </div>

          {node.badge && <span className="tree-badge">{node.badge}</span>}
          {node.severity && <span className={`sev-dot sev-${node.severity}`} />}
        </div>

        {hasChildren && isOpen && (
          <div>{node.children.map((child) => renderNode(child, depth + 1))}</div>
        )}
      </div>
    );
  };

  if (collapsed) {
    return (
      <aside className="panel panel-left panel-collapsed-rail">
        <button
          className="icon-btn"
          onClick={onToggleCollapse}
          title="Expandir Árvore do Projeto"
        >
          <PanelLeftOpen size={15} />
        </button>
        <button
          className="collapsed-rail-label"
          onClick={onToggleCollapse}
          title="Expandir Árvore do Projeto"
        >
          ÁRVORE
        </button>
      </aside>
    );
  }

  return (
    <aside className="panel panel-left">
      <div className="panel-header">
        <span>ÁRVORE DO PROJETO</span>
        <button
          className="icon-btn"
          onClick={onToggleCollapse}
          title="Recolher Árvore do Projeto"
        >
          <PanelLeftClose size={14} />
        </button>
      </div>
      <div className="tree-search">
        <Search size={13} />
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Buscar GPIO, placa, seção..."
        />
      </div>
      <div className="panel-scroll tree-body">
        {filteredTree ? (
          renderNode(filteredTree, 0)
        ) : (
          <div className="empty-hint">Nenhum item encontrado.</div>
        )}
      </div>
    </aside>
  );
};
