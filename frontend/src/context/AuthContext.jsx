import React, { createContext, useContext, useState, useEffect } from 'react';
import { authApi } from '../services/api';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [token, setToken] = useState(() => localStorage.getItem('idp_access_token'));
  const [isLoading, setIsLoading] = useState(true);

  // Validate session on startup
  useEffect(() => {
    async function verifyAuth() {
      const storedToken = localStorage.getItem('idp_access_token');
      if (!storedToken) {
        setIsLoading(false);
        return;
      }

      try {
        const userData = await authApi.getMe();
        setUser(userData);
        setToken(storedToken);
      } catch (err) {
        console.warn('Session verification failed or expired:', err.message);
        localStorage.removeItem('idp_access_token');
        setUser(null);
        setToken(null);
      } finally {
        setIsLoading(false);
      }
    }

    verifyAuth();
  }, []);

  const login = async (email, password) => {
    const data = await authApi.login({ email, password });
    if (data.access_token) {
      localStorage.setItem('idp_access_token', data.access_token);
      setToken(data.access_token);
      const userData = await authApi.getMe();
      setUser(userData);
      return userData;
    }
    throw new Error('Authentication failed: No access token received.');
  };

  const register = async (email, password, fullName) => {
    const registeredUser = await authApi.register({
      email,
      password,
      full_name: fullName,
    });
    // Auto login after registration
    if (registeredUser) {
      return await login(email, password);
    }
    return registeredUser;
  };

  const logout = () => {
    localStorage.removeItem('idp_access_token');
    setUser(null);
    setToken(null);
  };

  const value = {
    user,
    token,
    isAuthenticated: !!user && !!token,
    isLoading,
    login,
    register,
    logout,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
