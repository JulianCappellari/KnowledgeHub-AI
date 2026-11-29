"use client";

import { BookOpen, CircleAlert, X } from "lucide-react";
import { type ReactNode, useEffect, useRef } from "react";
import { statusName } from "../lib/api";

export function Brand({ compact = false }: { compact?: boolean }) {
  return <div className="brand"><span className="brand-mark" aria-hidden="true"><BookOpen size={21} strokeWidth={2.2} /></span>
    {!compact && <span>KnowledgeHub <small>AI</small></span>}</div>;
}

export function ErrorNote({ children }: { children: ReactNode }) {
  return <div className="error-note" role="alert"><CircleAlert size={17} /> <span>{children}</span></div>;
}

export function Status({ value }: { value: string }) {
  return <span className={"status status-" + value}><i aria-hidden="true" />{statusName[value] ?? value}</span>;
}

export function Modal({ title, children, onClose }: { title: string; children: ReactNode; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    const previous = document.activeElement;
    element.showModal();
    return () => {
      element.close();
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus();
    };
  }, []);
  return <dialog ref={dialog} className="modal" aria-label={title} onCancel={(event) => { event.preventDefault(); onClose(); }}>
    <div className="modal-head"><h2>{title}</h2><button className="icon-button" aria-label="Cerrar" onClick={onClose}><X size={20} /></button></div>
    {children}
  </dialog>;
}

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return <div className="empty"><BookOpen size={26} strokeWidth={1.6} aria-hidden="true" />
    <h2>{title}</h2><div>{children}</div></div>;
}

export function FileTile({ ext }: { ext: string }) {
  const type = ext.split(".").pop()?.toLowerCase() ?? "txt";
  return <span className={`file-tile file-${type}`} aria-hidden="true">{type.toUpperCase()}</span>;
}
