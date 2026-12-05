import React, { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { MoreHorizontal } from 'lucide-react';
import { clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

export function ActionMenu({
  items = [],
  triggerLabel = 'More actions',
  align = 'right',
  trigger,
  className = '',
}) {
  const [isOpen, setIsOpen] = useState(false);
  const [coords, setCoords] = useState({ top: 0, left: 0 });
  const triggerRef = useRef(null);
  const menuRef = useRef(null);
  const menuId = useId();

  const updatePosition = () => {
    const btn = triggerRef.current;
    if (!btn) return;
    const rect = btn.getBoundingClientRect();
    const menuWidth = 192;
    const left =
      align === 'left'
        ? Math.max(8, Math.min(rect.left, window.innerWidth - menuWidth - 8))
        : Math.max(8, Math.min(rect.right - menuWidth, window.innerWidth - menuWidth - 8));
    const estimatedHeight = Math.min(items.length * 36 + 16, 280);
    const fitsBelow = rect.bottom + 6 + estimatedHeight <= window.innerHeight;
    const top = fitsBelow
      ? rect.bottom + 6
      : Math.max(8, rect.top - estimatedHeight - 6);
    setCoords({ top, left });
  };

  useEffect(() => {
    if (!isOpen) return undefined;
    updatePosition();

    const rafId = window.requestAnimationFrame(() => {
      const firstItem = menuRef.current?.querySelector('[role="menuitem"]:not([disabled])');
      firstItem?.focus();
    });

    const handlePointerDown = (e) => {
      if (
        menuRef.current?.contains(e.target) ||
        triggerRef.current?.contains(e.target)
      ) {
        return;
      }
      setIsOpen(false);
    };

    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        setIsOpen(false);
        triggerRef.current?.focus();
      }
    };

    const handleScrollOrResize = () => setIsOpen(false);

    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    window.addEventListener('resize', handleScrollOrResize);
    window.addEventListener('scroll', handleScrollOrResize, true);
    return () => {
      window.cancelAnimationFrame(rafId);
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
      window.removeEventListener('resize', handleScrollOrResize);
      window.removeEventListener('scroll', handleScrollOrResize, true);
    };
  }, [isOpen, items.length, align]);

  const handleMenuKeyDown = (e) => {
    const menuItems = Array.from(
      menuRef.current?.querySelectorAll('[role="menuitem"]:not([disabled])') || []
    );
    if (menuItems.length === 0) return;
    const currentIdx = menuItems.indexOf(document.activeElement);
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      menuItems[(currentIdx + 1) % menuItems.length]?.focus();
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      menuItems[(currentIdx - 1 + menuItems.length) % menuItems.length]?.focus();
    } else if (e.key === 'Home') {
      e.preventDefault();
      menuItems[0]?.focus();
    } else if (e.key === 'End') {
      e.preventDefault();
      menuItems[menuItems.length - 1]?.focus();
    }
  };

  return (
    <div className={twMerge(clsx('inline-flex', className))}>
      <button
        ref={triggerRef}
        type="button"
        aria-label={triggerLabel}
        aria-haspopup="menu"
        aria-expanded={isOpen}
        aria-controls={isOpen ? menuId : undefined}
        onClick={() => setIsOpen((prev) => !prev)}
        className="inline-flex items-center justify-center min-w-[34px] min-h-[34px] p-1.5 rounded-md border border-edge-strong/70 bg-panel text-ink-secondary hover:text-ink hover:bg-hover hover:border-edge-strong transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary"
      >
        {trigger || <MoreHorizontal className="w-4 h-4" aria-hidden="true" />}
      </button>

      {isOpen &&
        createPortal(
          <div
            id={menuId}
            ref={menuRef}
            role="menu"
            aria-label={triggerLabel}
            onKeyDown={handleMenuKeyDown}
            style={{ position: 'fixed', top: `${coords.top}px`, left: `${coords.left}px`, width: '192px' }}
            className="z-50 bg-panel border border-edge rounded-lg p-1 shadow-lg focus:outline-none"
          >
            {items.map((item, idx) => {
              if (item.divider) {
                return <div key={`div-${idx}`} role="separator" className="my-1 border-t border-edge" />;
              }
              return (
                <button
                  key={item.id || item.label || idx}
                  type="button"
                  role="menuitem"
                  disabled={item.disabled}
                  onClick={() => {
                    setIsOpen(false);
                    item.onClick?.();
                  }}
                  className={clsx(
                    'w-full flex items-center gap-2 px-2.5 py-2 text-xs font-medium rounded-md text-left transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary disabled:opacity-50 disabled:cursor-not-allowed',
                    item.variant === 'danger'
                      ? 'text-status-danger hover:bg-status-danger-bg'
                      : 'text-ink-secondary hover:text-ink hover:bg-hover'
                  )}
                >
                  {item.icon && (
                    <span className="w-3.5 h-3.5 shrink-0" aria-hidden="true">
                      {item.icon}
                    </span>
                  )}
                  <span className="truncate">{item.label}</span>
                </button>
              );
            })}
          </div>,
          document.body
        )}
    </div>
  );
}
