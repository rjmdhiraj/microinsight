"use client";

import React, { useState, useEffect, useRef } from "react";
import {
  Search,
  LayoutDashboard,
  Server,
  Network,
  AlertTriangle,
  Flame,
  FileText,
  Activity,
  Layers,
  Sun,
  Moon,
  Laptop,
  ArrowRight,
  Command,
} from "lucide-react";
import { useTheme } from "@/components/theme-provider";

interface CommandItem {
  id: string;
  category: "Navigation" | "Actions" | "Preferences";
  title: string;
  subtitle?: string;
  icon: React.ReactNode;
  onSelect: () => void;
}

interface CommandPaletteProps {
  isOpen: boolean;
  onClose: () => void;
  onNavigate?: (tab: string) => void;
}

export function CommandPalette({ isOpen, onClose, onNavigate }: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [selectedIndex, setSelectedIndex] = useState(0);
  const { theme, toggleTheme } = useTheme();
  const inputRef = useRef<HTMLInputElement>(null);

  const items: CommandItem[] = [
    // Navigation
    {
      id: "nav-overview",
      category: "Navigation",
      title: "Overview Dashboard",
      subtitle: "System health, RPS, latency & error rates",
      icon: <LayoutDashboard className="w-4 h-4 text-[var(--accent)]" />,
      onSelect: () => {
        onNavigate?.("overview");
        onClose();
      },
    },
    {
      id: "nav-services",
      category: "Navigation",
      title: "Services Explorer",
      subtitle: "Monitored microservices and health status",
      icon: <Server className="w-4 h-4 text-emerald-500" />,
      onSelect: () => {
        onNavigate?.("services");
        onClose();
      },
    },
    {
      id: "nav-topology",
      category: "Navigation",
      title: "Service Topology Graph",
      subtitle: "5-service dependency graph and edge metrics",
      icon: <Network className="w-4 h-4 text-cyan-500" />,
      onSelect: () => {
        onNavigate?.("topology");
        onClose();
      },
    },
    {
      id: "nav-incidents",
      category: "Navigation",
      title: "Incidents & Root Cause Analysis",
      subtitle: "Multi-tiered evidence, confidence scores & RCA",
      icon: <Flame className="w-4 h-4 text-rose-500" />,
      onSelect: () => {
        onNavigate?.("incidents");
        onClose();
      },
    },
    {
      id: "nav-anomalies",
      category: "Navigation",
      title: "Statistical Anomalies",
      subtitle: "Rolling median and MAD deviations",
      icon: <AlertTriangle className="w-4 h-4 text-amber-500" />,
      onSelect: () => {
        onNavigate?.("anomalies");
        onClose();
      },
    },
    {
      id: "nav-logs",
      category: "Navigation",
      title: "Logs Explorer",
      subtitle: "Structured telemetry logs and error analysis",
      icon: <FileText className="w-4 h-4 text-[var(--color-text-secondary)]" />,
      onSelect: () => {
        onNavigate?.("logs");
        onClose();
      },
    },
    // Actions
    {
      id: "act-theme",
      category: "Preferences",
      title: `Toggle Theme (Current: ${theme})`,
      subtitle: "Switch between clean Light and Dark modes",
      icon: theme === "dark" ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4 text-indigo-400" />,
      onSelect: () => {
        toggleTheme();
        onClose();
      },
    },
  ];

  const filteredItems = items.filter(
    (item) =>
      item.title.toLowerCase().includes(query.toLowerCase()) ||
      (item.subtitle && item.subtitle.toLowerCase().includes(query.toLowerCase())) ||
      item.category.toLowerCase().includes(query.toLowerCase())
  );

  useEffect(() => {
    if (isOpen) {
      setQuery("");
      setSelectedIndex(0);
      setTimeout(() => inputRef.current?.focus(), 50);
    }
  }, [isOpen]);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (!isOpen) return;

      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        setSelectedIndex((prev) => (prev + 1 < filteredItems.length ? prev + 1 : 0));
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setSelectedIndex((prev) => (prev - 1 >= 0 ? prev - 1 : filteredItems.length - 1));
      } else if (e.key === "Enter") {
        e.preventDefault();
        if (filteredItems[selectedIndex]) {
          filteredItems[selectedIndex].onSelect();
        }
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, filteredItems, selectedIndex, onClose]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-24 px-4 bg-black/50 backdrop-blur-sm animate-in fade-in duration-150">
      <div
        className="glass-panel w-full max-w-xl rounded-2xl shadow-2xl overflow-hidden border border-[var(--border)] bg-[var(--surface-overlay)] text-[var(--color-text-primary)] animate-in zoom-in-95 duration-150"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Search Input */}
        <div className="flex items-center px-4 py-3.5 border-b border-[var(--border)] gap-3">
          <Search className="w-5 h-5 text-[var(--color-text-tertiary)] shrink-0" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setSelectedIndex(0);
            }}
            placeholder="Type a command, page, or search..."
            className="w-full bg-transparent border-0 outline-none text-sm placeholder-[var(--color-text-tertiary)] text-[var(--color-text-primary)]"
          />
          <kbd className="hidden sm:inline-flex items-center gap-0.5 px-2 py-0.5 text-[10px] font-mono rounded border border-[var(--border)] bg-[var(--surface)] text-[var(--color-text-secondary)]">
            ESC
          </kbd>
        </div>

        {/* Results List */}
        <div className="max-h-80 overflow-y-auto p-2 space-y-1">
          {filteredItems.length === 0 ? (
            <div className="py-8 text-center text-sm text-[var(--color-text-tertiary)]">
              No matching commands or pages found.
            </div>
          ) : (
            filteredItems.map((item, idx) => {
              const isSelected = idx === selectedIndex;
              return (
                <div
                  key={item.id}
                  onClick={item.onSelect}
                  onMouseEnter={() => setSelectedIndex(idx)}
                  className={`flex items-center justify-between px-3 py-2.5 rounded-xl cursor-pointer text-sm transition-colors ${
                    isSelected
                      ? "bg-[var(--accent)] text-white shadow-sm"
                      : "text-[var(--color-text-primary)] hover:bg-[var(--surface)]"
                  }`}
                >
                  <div className="flex items-center gap-3">
                    <div
                      className={`p-1.5 rounded-lg ${
                        isSelected ? "bg-white/20 text-white" : "bg-[var(--surface)] text-[var(--color-text-secondary)]"
                      }`}
                    >
                      {item.icon}
                    </div>
                    <div>
                      <div className="font-medium text-xs sm:text-sm">{item.title}</div>
                      {item.subtitle && (
                        <div
                          className={`text-[11px] truncate max-w-sm ${
                            isSelected ? "text-white/80" : "text-[var(--color-text-tertiary)]"
                          }`}
                        >
                          {item.subtitle}
                        </div>
                      )}
                    </div>
                  </div>
                  {isSelected && <ArrowRight className="w-4 h-4 text-white/80 shrink-0" />}
                </div>
              );
            })
          )}
        </div>

        {/* Footer info */}
        <div className="flex items-center justify-between px-4 py-2 border-t border-[var(--border)] text-[11px] text-[var(--color-text-tertiary)] bg-[var(--background-subtle)]">
          <div className="flex items-center gap-2">
            <span>Navigation:</span>
            <span className="font-mono">↑↓</span>
            <span>Select:</span>
            <span className="font-mono">↵</span>
          </div>
          <div className="flex items-center gap-1 font-mono">
            <Command className="w-3 h-3" />
            <span>MicroInsight Quick Palette</span>
          </div>
        </div>
      </div>
    </div>
  );
}
