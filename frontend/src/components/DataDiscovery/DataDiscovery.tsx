// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { useState } from 'react';
import { Box, Tab, Tabs, Typography } from '@mui/material';
import ProductBrowser from './ProductBrowser';
import CustomerBrowser from './CustomerBrowser';
import TableBrowser from './TableBrowser';

interface TabPanelProps {
  children?: React.ReactNode;
  index: number;
  value: number;
}

function TabPanel(props: TabPanelProps) {
  const { children, value, index, ...other } = props;

  return (
    <div
      role="tabpanel"
      hidden={value !== index}
      id={`data-discovery-tabpanel-${index}`}
      aria-labelledby={`data-discovery-tab-${index}`}
      {...other}
    >
      {value === index && <Box sx={{ pt: 3 }}>{children}</Box>}
    </div>
  );
}

export default function DataDiscovery() {
  const [activeTab, setActiveTab] = useState(0);

  const handleTabChange = (_event: React.SyntheticEvent, newValue: number) => {
    setActiveTab(newValue);
  };

  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        Data Discovery
      </Typography>
      <Typography variant="body1" color="text.secondary" paragraph>
        Browse and explore structured data from the Northwind database.
      </Typography>

      <Box sx={{ borderBottom: 1, borderColor: 'divider' }}>
        <Tabs value={activeTab} onChange={handleTabChange}>
          <Tab label="Products" />
          <Tab label="Customers" />
          <Tab label="Tables" />
        </Tabs>
      </Box>

      <TabPanel value={activeTab} index={0}>
        <ProductBrowser />
      </TabPanel>
      <TabPanel value={activeTab} index={1}>
        <CustomerBrowser />
      </TabPanel>
      <TabPanel value={activeTab} index={2}>
        <TableBrowser />
      </TabPanel>
    </Box>
  );
}
