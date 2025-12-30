// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { BrowserRouter as Router, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ThemeProvider, createTheme } from '@mui/material/styles';
import CssBaseline from '@mui/material/CssBaseline';
import AppLayout from './components/layout/AppLayout';
import Dashboard from './components/Dashboard/Dashboard';
import DataDiscovery from './components/DataDiscovery/DataDiscovery';
import SemanticSearch from './components/SemanticSearch/SemanticSearch';
import GraphVisualization from './components/GraphVisualization/GraphVisualization';
import NaturalLanguageQuery from './components/NaturalLanguageQuery/NaturalLanguageQuery';
import AgentOrchestrator from './components/AgentOrchestrator/AgentOrchestrator';

// Create a client
const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

// Create theme
const theme = createTheme({
  palette: {
    primary: {
      main: '#1976d2',
    },
    secondary: {
      main: '#dc004e',
    },
  },
  typography: {
    fontFamily: [
      '-apple-system',
      'BlinkMacSystemFont',
      '"Segoe UI"',
      'Roboto',
      '"Helvetica Neue"',
      'Arial',
      'sans-serif',
    ].join(','),
  },
});

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider theme={theme}>
        <CssBaseline />
        <Router>
          <AppLayout>
            <Routes>
              <Route path="/" element={<Dashboard />} />
              <Route path="/discover" element={<DataDiscovery />} />
              <Route path="/search" element={<SemanticSearch />} />
              <Route path="/graph" element={<GraphVisualization />} />
              <Route path="/query" element={<NaturalLanguageQuery />} />
              <Route path="/orchestrate" element={<AgentOrchestrator />} />
            </Routes>
          </AppLayout>
        </Router>
      </ThemeProvider>
    </QueryClientProvider>
  );
}

export default App;
