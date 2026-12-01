import React, { useState } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { FileText, Lock, Mail, User, ArrowRight, AlertCircle, ShieldCheck } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { Card } from '../components/ui/Card';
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
    <div className="min-h-screen bg-surface-950 text-slate-100 flex flex-col items-center justify-center p-4 sm:p-6">
      <div className="max-w-md w-full space-y-6">
        {/* Brand Logo & Header */}
        <div className="text-center space-y-2">
          <div className="w-12 h-12 rounded-2xl bg-brand-500/10 border border-brand-500/30 text-brand-400 flex items-center justify-center mx-auto shadow-sm">
            <FileText className="w-6 h-6" />
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-white">
            Intelligent Document Processing
          </h1>
          <p className="text-xs text-slate-400">
            Sign in to access your secure document extraction workspace
          </p>
        </div>

        {/* Auth Card */}
        <Card className="p-6 sm:p-8 space-y-6 border-slate-800 bg-surface-900/90 shadow-2xl">
          {/* Tab Switcher */}
          <div className="grid grid-cols-2 p-1 bg-surface-950/80 rounded-xl border border-slate-800 text-xs font-semibold">
            <button
              type="button"
              onClick={() => { setIsRegister(false); setError(''); }}
              className={`py-2 rounded-lg transition-all ${
                !isRegister
                  ? 'bg-brand-600 text-white shadow-sm'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => { setIsRegister(true); setError(''); }}
              className={`py-2 rounded-lg transition-all ${
                isRegister
                  ? 'bg-brand-600 text-white shadow-sm'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Create Account
            </button>
          </div>

          {/* Error Alert */}
          {error && (
            <div className="p-3.5 bg-rose-500/10 border border-rose-500/30 rounded-xl flex items-center gap-2.5 text-xs text-rose-300">
              <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {/* Form */}
          <form onSubmit={handleSubmit} className="space-y-4">
            {isRegister && (
              <Input
                label="Full Name"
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
              placeholder="user@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              leftIcon={<Mail className="w-4 h-4" />}
              required
            />

            <Input
              label="Password"
              type="password"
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
              className="w-full mt-2"
              rightIcon={<ArrowRight className="w-4 h-4" />}
            >
              {isRegister ? 'Register & Continue' : 'Sign In'}
            </Button>
          </form>

          {/* Security Badge & Dev Helper */}
          <div className="pt-2 border-t border-slate-800/80 flex items-center justify-between text-xs text-slate-400">
            <span className="flex items-center gap-1">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
              JWT Secured
            </span>
            {import.meta.env.DEV && (
              <button
                type="button"
                onClick={handleFillDemo}
                className="text-brand-400 hover:text-brand-300 font-medium transition-colors"
              >
                Fill Dev Placeholder
              </button>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}
