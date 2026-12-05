import React, { useState } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import {
  FileText,
  Lock,
  Mail,
  User,
  ArrowRight,
  AlertCircle,
  ShieldCheck,
  Sun,
  Moon,
} from 'lucide-react';
import { clsx } from 'clsx';
import { useAuth } from '../context/AuthContext';
import { useTheme } from '../context/ThemeContext';
import { Input } from '../components/ui/Input';
import { Button } from '../components/ui/Button';
import { useToast } from '../context/ToastContext';
import { extractApiErrorMessage } from '../utils/errorMessage';

export function LoginPage() {
  const [isRegister, setIsRegister] = useState(false);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [error, setError] = useState('');
  const [isLoading, setIsLoading] = useState(false);

  const { login, register } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const navigate = useNavigate();
  const location = useLocation();
  const toast = useToast();

  const from = location.state?.from?.pathname || '/dashboard';

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setIsLoading(true);

    try {
      if (isRegister) {
        if (!fullName.trim()) {
          throw new Error('Full name is required.');
        }
        await register(email, password, fullName);
        toast.success('Account created successfully!');
      } else {
        await login(email, password);
        toast.success('Logged in successfully.');
      }
      navigate(from, { replace: true });
    } catch (err) {
      const msg = extractApiErrorMessage(err, 'Authentication failed.');
      setError(msg);
      toast.error(msg);
    } finally {
      setIsLoading(false);
    }
  };

  // Development-only convenience prefill (never bundles real credentials in production builds)
  const demoEmail = import.meta.env.DEV ? (import.meta.env.VITE_DEMO_EMAIL || 'demo@idp.local') : '';
  const demoPassword = import.meta.env.DEV ? (import.meta.env.VITE_DEMO_PASSWORD || '') : '';
  const handleFillDemo = () => {
    if (!import.meta.env.DEV) return;
    setEmail(demoEmail);
    if (demoPassword) setPassword(demoPassword);
  };

  return (
    <div className="min-h-screen bg-canvas text-ink grid grid-cols-1 lg:grid-cols-12">
      {/* Left Archival Overview Panel */}
      <aside className="order-2 lg:order-1 lg:col-span-5 bg-[#1C1917] text-[#FBF9F5] p-6 sm:p-10 lg:p-14 flex flex-col justify-between border-t lg:border-t-0 lg:border-r border-edge">
        <div className="space-y-6">
          <div className="flex items-center gap-2.5 text-sm font-semibold tracking-tight text-[#FBF9F5]">
            <FileText className="w-5 h-5 text-[#F97316] shrink-0" aria-hidden="true" />
            <span className="font-serif text-base">IDP System</span>
          </div>

          <div className="space-y-3 pt-2 lg:pt-6">
            <h2 className="font-serif text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight text-[#FBF9F5] leading-tight max-w-md [text-wrap:balance]">
              Document extraction, grounding, and human review.
            </h2>
            <p className="text-sm text-[#D6CEC0] max-w-md leading-relaxed">
              Local-first OCR and structured field extraction with confidence scoring, PII masking, and approval trails.
            </p>
          </div>
        </div>

        <div className="pt-6 mt-8 border-t border-[#44403C] grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs text-[#D6CEC0]">
          <div>
            <p className="font-semibold text-[#FFFFFF] mb-1">Local-First Execution</p>
            <p>Self-hosted processing with no external cloud dependency required.</p>
          </div>
          <div>
            <p className="font-semibold text-[#FFFFFF] mb-1">Human-in-the-Loop</p>
            <p>Confidence indicators, field edits, and workflow approvals stay distinct.</p>
          </div>
        </div>
      </aside>

      {/* Right Prominent Auth Workspace */}
      <main className="order-1 lg:order-2 lg:col-span-7 flex flex-col items-center justify-center p-5 sm:p-8 lg:p-12">
        <div className="w-full max-w-md bg-panel border border-edge border-t-[3px] border-t-ink rounded-lg p-6 sm:p-8 space-y-5">
            {/* Compact Header + Theme Toggle */}
            <div className="flex items-start justify-between gap-3">
              <div className="space-y-1">
                <div className="flex items-center gap-2 text-xs font-semibold text-accent lg:hidden">
                  <FileText className="w-4 h-4 shrink-0" aria-hidden="true" />
                  <span className="font-serif text-sm text-ink">IDP System</span>
                </div>
                <h1 className="font-serif text-xl sm:text-2xl font-bold tracking-tight text-ink">
                  {isRegister ? 'Create workspace account' : 'Sign in to workspace'}
                </h1>
                <p className="text-xs text-ink-muted [text-wrap:pretty]">
                  {isRegister
                    ? 'Register a reviewer account to manage documents'
                    : 'Enter your credentials to inspect documents and review queues'}
                </p>
              </div>
              <button
                type="button"
                onClick={toggleTheme}
                aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
                title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
                className="inline-flex items-center justify-center min-w-[34px] min-h-[34px] p-1.5 rounded-md border border-edge bg-subtle text-ink-secondary hover:text-ink hover:bg-hover transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary shrink-0"
              >
                {theme === 'dark' ? (
                  <Sun className="w-4 h-4" aria-hidden="true" />
                ) : (
                  <Moon className="w-4 h-4" aria-hidden="true" />
                )}
              </button>
            </div>

            {/* Flat Underline Mode Tabs (no nested card border well) */}
            <div
              role="tablist"
              aria-label="Authentication mode"
              className="flex border-b border-edge gap-5"
            >
              <button
                type="button"
                role="tab"
                aria-selected={!isRegister}
                onClick={() => {
                  setIsRegister(false);
                  setError('');
                }}
                className={clsx(
                  'pb-2.5 text-xs font-semibold border-b-2 -mb-px transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary',
                  !isRegister
                    ? 'border-accent text-ink'
                    : 'border-transparent text-ink-muted hover:text-ink'
                )}
              >
                Sign In
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={isRegister}
                onClick={() => {
                  setIsRegister(true);
                  setError('');
                }}
                className={clsx(
                  'pb-2.5 text-xs font-semibold border-b-2 -mb-px transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary',
                  isRegister
                    ? 'border-accent text-ink'
                    : 'border-transparent text-ink-muted hover:text-ink'
                )}
              >
                Create Account
              </button>
            </div>

            {/* Inline Error Alert */}
            {error && (
              <div
                role="alert"
                className="p-3 bg-status-danger-bg border border-status-danger/30 rounded-md flex items-center gap-2.5 text-xs text-status-danger font-medium"
              >
                <AlertCircle className="w-4 h-4 shrink-0" aria-hidden="true" />
                <span>{error}</span>
              </div>
            )}

            {/* Auth Form */}
            <form onSubmit={handleSubmit} className="space-y-4">
              {isRegister && (
                <Input
                  label="Full Name"
                  autoComplete="name"
                  placeholder="e.g. Jane Doe"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  leftIcon={<User className="w-4 h-4" />}
                  required
                />
              )}

              <Input
                label="Email Address"
                type="email"
                autoComplete="email"
                placeholder="user@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                leftIcon={<Mail className="w-4 h-4" />}
                required
              />

              <Input
                label="Password"
                type="password"
                autoComplete={isRegister ? 'new-password' : 'current-password'}
                placeholder="••••••••••••"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                leftIcon={<Lock className="w-4 h-4" />}
                required
              />

              <Button
                type="submit"
                variant="primary"
                size="md"
                isLoading={isLoading}
                className="w-full"
                rightIcon={<ArrowRight className="w-4 h-4" />}
              >
                {isRegister ? 'Register & Continue' : 'Sign In'}
              </Button>
            </form>

            {/* Footer */}
            <div className="pt-3 border-t border-edge flex items-center justify-between text-xs text-ink-muted">
              <span className="inline-flex items-center gap-1.5">
                <ShieldCheck className="w-3.5 h-3.5 text-status-success shrink-0" aria-hidden="true" />
                <span>Authenticated Session</span>
              </span>
              {import.meta.env.DEV && (
                <button
                  type="button"
                  onClick={handleFillDemo}
                  className="text-accent hover:underline font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-secondary rounded"
                >
                  Fill Dev Placeholder
                </button>
              )}
            </div>
          </div>
      </main>
    </div>
  );
}
