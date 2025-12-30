// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { useEffect, useRef } from 'react';
import * as d3 from 'd3';
import type { GraphData, GraphNode } from '../../types';

interface KnowledgeGraphProps {
  data: GraphData;
}

interface D3Node extends d3.SimulationNodeDatum, GraphNode {
  x?: number;
  y?: number;
}

interface D3Edge {
  id: string;
  source: string | D3Node;
  target: string | D3Node;
  label: string;
  properties?: Record<string, any>;
}

export default function KnowledgeGraph({ data }: KnowledgeGraphProps) {
  const svgRef = useRef<SVGSVGElement>(null);

  useEffect(() => {
    if (!svgRef.current || !data || data.nodes.length === 0) return;

    // Clear previous content
    d3.select(svgRef.current).selectAll('*').remove();

    const width = 800;
    const height = 600;

    const svg = d3
      .select(svgRef.current)
      .attr('width', width)
      .attr('height', height)
      .attr('viewBox', [0, 0, width, height]);

    // Add zoom behavior
    const g = svg.append('g');
    const zoom = d3.zoom<SVGSVGElement, unknown>()
      .scaleExtent([0.1, 4])
      .on('zoom', (event) => {
        g.attr('transform', event.transform);
      });

    svg.call(zoom);

    // Define node colors by type
    const colorScale = d3.scaleOrdinal<string>()
      .domain(['product', 'customer', 'supplier', 'order', 'document', 'employee'])
      .range(['#1976d2', '#2e7d32', '#ed6c02', '#9c27b0', '#d32f2f', '#0288d1']);

    // Create force simulation
    const nodes: D3Node[] = data.nodes.map(d => ({ ...d }));
    const edges: D3Edge[] = data.edges.map(d => ({ ...d }));

    const simulation = d3.forceSimulation(nodes)
      .force('link', d3.forceLink<D3Node, D3Edge>(edges)
        .id(d => d.id)
        .distance(100))
      .force('charge', d3.forceManyBody().strength(-300))
      .force('center', d3.forceCenter(width / 2, height / 2))
      .force('collision', d3.forceCollide().radius(30));

    // Draw edges
    const link = g
      .append('g')
      .selectAll('line')
      .data(edges)
      .join('line')
      .attr('stroke', '#999')
      .attr('stroke-opacity', 0.6)
      .attr('stroke-width', 2);

    // Draw edge labels
    const linkLabel = g
      .append('g')
      .selectAll('text')
      .data(edges)
      .join('text')
      .attr('font-size', 10)
      .attr('fill', '#666')
      .attr('text-anchor', 'middle')
      .text(d => d.label);

    // Draw nodes
    const node = g
      .append('g')
      .selectAll('circle')
      .data(nodes)
      .join('circle')
      .attr('r', 10)
      .attr('fill', d => colorScale(d.type))
      .attr('stroke', '#fff')
      .attr('stroke-width', 2)
      .style('cursor', 'pointer')
      .call(
        d3.drag<SVGCircleElement, D3Node>()
          .on('start', (event, d) => {
            if (!event.active) simulation.alphaTarget(0.3).restart();
            d.fx = d.x;
            d.fy = d.y;
          })
          .on('drag', (event, d) => {
            d.fx = event.x;
            d.fy = event.y;
          })
          .on('end', (event, d) => {
            if (!event.active) simulation.alphaTarget(0);
            d.fx = null;
            d.fy = null;
          }) as any
      );

    // Add node labels
    const label = g
      .append('g')
      .selectAll('text')
      .data(nodes)
      .join('text')
      .attr('font-size', 12)
      .attr('font-weight', 'bold')
      .attr('fill', '#333')
      .attr('text-anchor', 'middle')
      .attr('dy', 25)
      .text(d => d.label);

    // Add tooltips
    node.append('title')
      .text(d => {
        const props = d.properties
          ? Object.entries(d.properties)
              .map(([k, v]) => `${k}: ${v}`)
              .join('\n')
          : '';
        return `${d.label}\nType: ${d.type}\n${props}`;
      });

    // Update positions on simulation tick
    simulation.on('tick', () => {
      link
        .attr('x1', d => {
          const source = d.source as D3Node;
          return source.x || 0;
        })
        .attr('y1', d => {
          const source = d.source as D3Node;
          return source.y || 0;
        })
        .attr('x2', d => {
          const target = d.target as D3Node;
          return target.x || 0;
        })
        .attr('y2', d => {
          const target = d.target as D3Node;
          return target.y || 0;
        });

      linkLabel
        .attr('x', d => {
          const source = d.source as D3Node;
          const target = d.target as D3Node;
          return ((source.x || 0) + (target.x || 0)) / 2;
        })
        .attr('y', d => {
          const source = d.source as D3Node;
          const target = d.target as D3Node;
          return ((source.y || 0) + (target.y || 0)) / 2;
        });

      node
        .attr('cx', d => d.x || 0)
        .attr('cy', d => d.y || 0);

      label
        .attr('x', d => d.x || 0)
        .attr('y', d => d.y || 0);
    });

    // Cleanup
    return () => {
      simulation.stop();
    };
  }, [data]);

  return (
    <div style={{ width: '100%', overflow: 'auto' }}>
      <svg
        ref={svgRef}
        style={{
          border: '1px solid #ddd',
          borderRadius: '4px',
          backgroundColor: '#fafafa',
        }}
      />
      <div style={{ marginTop: '10px', fontSize: '12px', color: '#666' }}>
        <strong>Legend:</strong> Drag nodes to reposition • Scroll to zoom • Click and drag background to pan
      </div>
    </div>
  );
}
