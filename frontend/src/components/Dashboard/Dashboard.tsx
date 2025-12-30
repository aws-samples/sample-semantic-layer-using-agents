// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import {
  Box,
  Card,
  CardContent,
  Grid,
  Typography,
  Paper,
} from '@mui/material';
import {
  Storage as StorageIcon,
  People as PeopleIcon,
  ShoppingCart as OrdersIcon,
  Description as DocumentsIcon,
} from '@mui/icons-material';
import { useQuery } from '@tanstack/react-query';
import apiService from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import ErrorDisplay from '../common/ErrorDisplay';

interface StatCardProps {
  title: string;
  value: number;
  icon: React.ReactElement;
  color: string;
}

function StatCard({ title, value, icon, color }: StatCardProps) {
  return (
    <Card elevation={2}>
      <CardContent>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
          <Box
            sx={{
              backgroundColor: color,
              borderRadius: 2,
              p: 1.5,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            {icon}
          </Box>
          <Box sx={{ flexGrow: 1 }}>
            <Typography variant="body2" color="text.secondary" gutterBottom>
              {title}
            </Typography>
            <Typography variant="h4" component="div">
              {value.toLocaleString()}
            </Typography>
          </Box>
        </Box>
      </CardContent>
    </Card>
  );
}

export default function Dashboard() {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['dashboardStats'],
    queryFn: () => apiService.getDashboardStats(),
    staleTime: 5 * 60 * 1000, // 5 minutes
  });

  if (isLoading) {
    return <LoadingSpinner message="Loading dashboard statistics..." />;
  }

  if (error) {
    return <ErrorDisplay error={error as Error} onRetry={() => refetch()} />;
  }

  const stats = data || {
    total_products: 0,
    total_customers: 0,
    total_orders: 0,
    total_documents: 0,
    recent_activity: [],
  };

  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        Dashboard
      </Typography>
      <Typography variant="body1" color="text.secondary" paragraph>
        Welcome to the Semantic Layer Explorer. View statistics and navigate to different features using the menu.
      </Typography>

      <Grid container spacing={3} sx={{ mb: 4 }}>
        <Grid item xs={12} sm={6} md={3}>
          <StatCard
            title="Products"
            value={stats.total_products}
            icon={<StorageIcon sx={{ color: 'white', fontSize: 30 }} />}
            color="#1976d2"
          />
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <StatCard
            title="Customers"
            value={stats.total_customers}
            icon={<PeopleIcon sx={{ color: 'white', fontSize: 30 }} />}
            color="#2e7d32"
          />
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <StatCard
            title="Orders"
            value={stats.total_orders}
            icon={<OrdersIcon sx={{ color: 'white', fontSize: 30 }} />}
            color="#ed6c02"
          />
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <StatCard
            title="Documents"
            value={stats.total_documents}
            icon={<DocumentsIcon sx={{ color: 'white', fontSize: 30 }} />}
            color="#9c27b0"
          />
        </Grid>
      </Grid>

      <Grid container spacing={3}>
        <Grid item xs={12} md={6}>
          <Paper elevation={2} sx={{ p: 3 }}>
            <Typography variant="h6" gutterBottom>
              About This System
            </Typography>
            <Typography variant="body2" paragraph>
              The Semantic Layer provides AI-ready access to diverse data sources through a unified interface.
            </Typography>
            <Typography variant="body2" component="div">
              <strong>Key Features:</strong>
            </Typography>
            <ul>
              <li>
                <Typography variant="body2">
                  <strong>Data Discovery:</strong> Browse and explore structured data from the Northwind database
                </Typography>
              </li>
              <li>
                <Typography variant="body2">
                  <strong>Semantic Search:</strong> Find products and documents using natural language
                </Typography>
              </li>
              <li>
                <Typography variant="body2">
                  <strong>Knowledge Graph:</strong> Visualize relationships between entities
                </Typography>
              </li>
              <li>
                <Typography variant="body2">
                  <strong>Natural Language Query:</strong> Ask questions in plain English
                </Typography>
              </li>
            </ul>
          </Paper>
        </Grid>

        <Grid item xs={12} md={6}>
          <Paper elevation={2} sx={{ p: 3 }}>
            <Typography variant="h6" gutterBottom>
              Quick Start
            </Typography>
            <Typography variant="body2" paragraph>
              Get started with these common tasks:
            </Typography>
            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
              <Card variant="outlined">
                <CardContent>
                  <Typography variant="subtitle2" gutterBottom>
                    1. Explore Products
                  </Typography>
                  <Typography variant="body2" color="text.secondary">
                    Go to Data Discovery to browse the product catalog and view details
                  </Typography>
                </CardContent>
              </Card>
              <Card variant="outlined">
                <CardContent>
                  <Typography variant="subtitle2" gutterBottom>
                    2. Search for Information
                  </Typography>
                  <Typography variant="body2" color="text.secondary">
                    Use Semantic Search to find products and documents using natural language
                  </Typography>
                </CardContent>
              </Card>
              <Card variant="outlined">
                <CardContent>
                  <Typography variant="subtitle2" gutterBottom>
                    3. Visualize Relationships
                  </Typography>
                  <Typography variant="body2" color="text.secondary">
                    Explore the Knowledge Graph to see how entities are connected
                  </Typography>
                </CardContent>
              </Card>
              <Card variant="outlined">
                <CardContent>
                  <Typography variant="subtitle2" gutterBottom>
                    4. Ask Questions
                  </Typography>
                  <Typography variant="body2" color="text.secondary">
                    Try the Natural Language Query interface to ask questions about your data
                  </Typography>
                </CardContent>
              </Card>
            </Box>
          </Paper>
        </Grid>
      </Grid>
    </Box>
  );
}
