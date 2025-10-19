#!/usr/bin/env python3
"""
Generate choropleth maps for LAPD helicopter aggregate data.

Uses natural breaks (Jenks) classification to show spatial patterns
in helicopter activity across different geographic boundaries.
"""

from pathlib import Path
from typing import Optional, Tuple
import geopandas as gpd
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.colors import ListedColormap, BoundaryNorm
import mapclassify as mc
import numpy as np
import warnings

# Suppress matplotlib warnings about tight_layout
warnings.filterwarnings('ignore', category=UserWarning)

# Set Roboto font for all text
plt.rcParams['font.family'] = 'sans-serif'
plt.rcParams['font.sans-serif'] = ['Roboto', 'Arial', 'Helvetica', 'DejaVu Sans']

# ColorBrewer palettes for single-hue sequential schemes
COLORBREWER_PALETTES = {
    'YlOrRd': ['#ffffb2', '#fed976', '#feb24c', '#fd8d3c', '#fc4e2a', '#e31a1c', '#b10026'],
    'Reds': ['#fee5d9', '#fcbba1', '#fc9272', '#fb6a4a', '#ef3b2c', '#cb181d', '#99000d'],
    'Oranges': ['#feedde', '#fdd0a2', '#fdae6b', '#fd8d3c', '#f16913', '#d94801', '#8c2d04'],
    'Blues': ['#eff3ff', '#c6dbef', '#9ecae1', '#6baed6', '#4292c6', '#2171b5', '#084594'],
}

# Project paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
AGGREGATES_DIR = DATA_DIR / "aggregates"
VISUALS_DIR = PROJECT_ROOT / "visuals"


def load_aggregate(layer: str, year: int) -> Optional[gpd.GeoDataFrame]:
    """Load aggregate GeoJSON for a given layer and year.
    
    Args:
        layer: One of 'divisions', 'reporting_districts', 'neighborhoods', 'h3'
        year: Year to load (e.g., 2025)
    
    Returns:
        GeoDataFrame or None if file doesn't exist
    """
    if layer == "h3":
        filename = f"h3_res7_{year}.geojson"
    else:
        filename = f"{layer}_{year}.geojson"
    
    filepath = AGGREGATES_DIR / layer / str(year) / filename
    
    if not filepath.exists():
        print(f"⚠️  File not found: {filepath}")
        return None
    
    print(f"Loading {filepath.name}...")
    gdf = gpd.read_file(filepath)
    return gdf


def create_choropleth(
    gdf: gpd.GeoDataFrame,
    value_col: str,
    title: str,
    subtitle: str,
    legend_title: str,
    scheme: str = "natural_breaks",
    k: int = 7,
    cmap_name: str = "YlOrRd",
    figsize: Tuple[float, float] = (16, 10),
    edgecolor: str = "#FFFFFF",
    linewidth: float = 0.5,
) -> Tuple[plt.Figure, plt.Axes]:
    """Create a choropleth map with natural breaks classification.
    
    Args:
        gdf: GeoDataFrame with geometries and value column
        value_col: Column name to map
        title: Map title
        subtitle: Map subtitle
        legend_title: Legend title
        scheme: Classification scheme ('natural_breaks', 'quantiles', 'equal_interval')
        k: Number of classes
        cmap_name: Matplotlib colormap name
        figsize: Figure size (width, height)
        edgecolor: Polygon edge color
        linewidth: Polygon edge width
    
    Returns:
        Tuple of (figure, axes)
    """
    # Reproject to a local projected CRS for correct aspect ratio (California Albers)
    # GeoJSON sources are typically EPSG:4326; plotting in degrees makes LA look too vertical
    try:
        if gdf.crs is None:
            # Assume WGS84 if missing (typical for GeoJSON), then project
            gdf_use = gdf.set_crs(epsg=4326, allow_override=True).to_crs(epsg=3310)
        elif not gdf.crs.is_projected:
            gdf_use = gdf.to_crs(epsg=3310)
        else:
            gdf_use = gdf
    except Exception:
        gdf_use = gdf

    # Remove missing values
    gdf_plot = gdf_use[gdf_use[value_col].notna()].copy()
    
    if len(gdf_plot) == 0:
        print(f"⚠️  No data to plot for {value_col}")
        return None, None
    
    # Compute class breaks
    values = gdf_plot[value_col].values
    
    if scheme == "natural_breaks":
        classifier = mc.NaturalBreaks(values, k=k)
    elif scheme == "quantiles":
        classifier = mc.Quantiles(values, k=k)
    elif scheme == "equal_interval":
        classifier = mc.EqualInterval(values, k=k)
    else:
        raise ValueError(f"Unknown scheme: {scheme}")
    
    # Get breaks (bins include upper bounds)
    bins = classifier.bins
    breaks = [values.min()] + list(bins)
    
    # Create discrete colormap
    # Use ColorBrewer palettes if available, otherwise fall back to matplotlib
    if cmap_name in COLORBREWER_PALETTES:
        colorbrewer_colors = COLORBREWER_PALETTES[cmap_name]
        # Use all colors if k matches, otherwise sample evenly
        if k == len(colorbrewer_colors):
            colors = colorbrewer_colors
        else:
            # Sample evenly from the palette
            indices = np.linspace(0, len(colorbrewer_colors) - 1, k).astype(int)
            colors = [colorbrewer_colors[i] for i in indices]
        cmap = ListedColormap(colors)
    else:
        base_cmap = plt.colormaps.get_cmap(cmap_name)
        colors = [base_cmap(i / (k - 1)) for i in range(k)]
        cmap = ListedColormap(colors)
    
    # Create normalization
    norm = BoundaryNorm(breaks, ncolors=k, clip=True)
    
    # Assign colors to each feature
    gdf_plot['map_class'] = classifier.yb
    
    # Create figure and axes without constrained_layout to avoid extra reserved columns
    fig = plt.figure(figsize=figsize)
    # Full-width axes with modest margins; this centers LA and maximizes map area
    ax = fig.add_axes([0.08, 0.06, 0.9, 0.84])  # [left, bottom, width, height]
    ax.set_aspect('equal')
    ax.axis('off')

    # Plot choropleth
    gdf_plot.plot(
        column=value_col,
        cmap=cmap,
        norm=norm,
        edgecolor=edgecolor,
        linewidth=linewidth,
        ax=ax,
        legend=False
    )

    # Center the map within axes with symmetric padding
    bounds = gdf_plot.total_bounds  # [minx, miny, maxx, maxy]
    minx, miny, maxx, maxy = bounds
    x_range = maxx - minx
    y_range = maxy - miny
    pad_x = x_range * 0.06
    pad_y = y_range * 0.06
    x_mid = (minx + maxx) / 2.0
    y_mid = (miny + maxy) / 2.0
    ax.set_xlim(x_mid - (x_range / 2.0) - pad_x, x_mid + (x_range / 2.0) + pad_x)
    ax.set_ylim(y_mid - (y_range / 2.0) - pad_y, y_mid + (y_range / 2.0) + pad_y)
    ax.set_anchor('C')

    # --- TEXT AND LEGEND ---

    # Add legend on left side, below subtitle
    legend_labels = []
    for i in range(len(breaks) - 1):
        lower = breaks[i]
        upper = breaks[i + 1]

        # Format numbers nicely
        if abs(lower) < 1 and abs(lower) > 0:
            lower_str = f"{lower:.1f}"
        else:
            lower_str = f"{lower:,.0f}"

        if abs(upper) < 1 and abs(upper) > 0:
            upper_str = f"{upper:.1f}"
        else:
            upper_str = f"{upper:,.0f}"

        legend_labels.append(f"{lower_str} – {upper_str}")

    legend_patches = [
        mpatches.Rectangle((0, 0), 1, 1, fc=colors[i], ec=edgecolor, linewidth=1)
        for i in range(k)
    ]

    legend = fig.legend(
        legend_patches,
        legend_labels,
        title=legend_title,
        loc='upper left',
        bbox_to_anchor=(0.01, 0.88),  # sits in the left margin area
        frameon=True,
        fancybox=False,
        shadow=False,
        fontsize=9,
        title_fontsize=10
    )
    legend.get_frame().set_facecolor('white')
    legend.get_frame().set_alpha(0.95)
    legend.get_frame().set_edgecolor('#DDDDDD')
    legend.get_frame().set_linewidth(0.5)

    # Add title and subtitle (Roboto Bold and Regular)
    fig.text(0.01, 0.98, title,
             ha='left', va='top', fontsize=18, weight='bold', color='#000000',
             family='sans-serif')
    fig.text(0.01, 0.95, subtitle,
             ha='left', va='top', fontsize=11, weight='normal', color='#555555',
             family='sans-serif')

    # Add source note
    source_text = "Source: FlightRadar24 helicopter tracking data, Jan–Oct 2025 | Analysis excludes LAPD heliport district (RD 119)"
    fig.text(0.01, 0.01, source_text,
             ha='left', va='bottom', fontsize=8, weight='normal', color='#555555',
             family='sans-serif')

    return fig, ax


def plot_all_aggregates(year: int = 2025, palette: str = "YlOrRd"):
    """Generate maps for all geographic aggregations.
    
    Args:
        year: Year to plot
        palette: ColorBrewer palette name (YlOrRd, Reds, Oranges, Blues)
    """
    VISUALS_DIR.mkdir(exist_ok=True)
    
    print(f"\n{'='*80}")
    print(f"Generating choropleth maps for {year}")
    print(f"{'='*80}\n")
    
    # Include palette in output filename if not default
    palette_suffix = f"_{palette.lower()}" if palette != "YlOrRd" else ""
    
    # Configuration for each layer
    configs = [
        {
            "layer": "neighborhoods",
            "value_col": "time_overhead_hr_per_sqmi",
            "title": "LAPD Helicopter Activity by LA City Neighborhood",
            "subtitle": "Hours of helicopter overhead per square mile (January–October 2025)",
            "legend_title": "Hours per sq mi",
            "output": f"neighborhoods_intensity_{year}{palette_suffix}.png",
            "k": 7,
        },
        {
            "layer": "divisions",
            "value_col": "time_overhead_hr_per_sqmi",
            "title": "LAPD Helicopter Activity by Division",
            "subtitle": "Hours of helicopter overhead per square mile (January–October 2025)",
            "legend_title": "Hours per sq mi",
            "output": f"divisions_intensity_{year}{palette_suffix}.png",
            "k": 6,
        },
        {
            "layer": "reporting_districts",
            "value_col": "time_overhead_hr_per_sqmi",
            "title": "LAPD Helicopter Activity by Reporting District",
            "subtitle": "Hours of helicopter overhead per square mile (January–October 2025)",
            "legend_title": "Hours per sq mi",
            "output": f"reporting_districts_intensity_{year}{palette_suffix}.png",
            "k": 7,
        },
        {
            "layer": "h3",
            "value_col": "time_overhead_hr",
            "title": "LAPD Helicopter Activity by Hexagonal Grid",
            "subtitle": "Hours of helicopter overhead per ~1 mile hexagon (January–October 2025)",
            "legend_title": "Hours",
            "output": f"h3_intensity_{year}{palette_suffix}.png",
            "k": 7,
        },
    ]
    
    for config in configs:
        print(f"\n{config['layer'].upper()}")
        print("-" * 80)
        
        # Load data
        gdf = load_aggregate(config["layer"], year)
        if gdf is None:
            continue
        
        # Check if value column exists
        if config["value_col"] not in gdf.columns:
            print(f"⚠️  Column '{config['value_col']}' not found in {config['layer']} data")
            print(f"   Available columns: {', '.join(gdf.columns)}")
            continue
        
        # Create map
        fig, ax = create_choropleth(
            gdf=gdf,
            value_col=config["value_col"],
            title=config["title"],
            subtitle=config["subtitle"],
            legend_title=config["legend_title"],
            k=config["k"],
            cmap_name=palette,
        )
        
        if fig is None:
            continue
        
        # Save map
        output_path = VISUALS_DIR / config["output"]
        fig.savefig(output_path, dpi=300, bbox_inches='tight', facecolor='white')
        plt.close(fig)
        
        print(f"✓ Saved: {output_path}")
        
        # Print summary stats
        values = gdf[config["value_col"]].dropna()
        print(f"  Value range: {values.min():.1f} – {values.max():.1f}")
        print(f"  Median: {values.median():.1f}")
        print(f"  Features: {len(gdf)}")
    
    print(f"\n{'='*80}")
    print(f"✓ All maps saved to {VISUALS_DIR}")
    print(f"{'='*80}\n")


def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Generate choropleth maps for LAPD helicopter data")
    parser.add_argument("--year", type=int, default=2025, help="Year to plot (default: 2025)")
    parser.add_argument(
        "--layer",
        choices=["divisions", "reporting_districts", "neighborhoods", "h3", "all"],
        default="all",
        help="Which layer to plot (default: all)"
    )
    parser.add_argument(
        "--palette",
        choices=["YlOrRd", "Reds", "Oranges", "Blues"],
        default="YlOrRd",
        help="ColorBrewer palette to use (default: YlOrRd)"
    )
    
    args = parser.parse_args()
    
    if args.layer == "all":
        plot_all_aggregates(args.year, args.palette)
    else:
        # Plot single layer
        VISUALS_DIR.mkdir(exist_ok=True)
        
        # Include palette in output filename if not default
        palette_suffix = f"_{args.palette.lower()}" if args.palette != "YlOrRd" else ""
        
        # Get config for this layer
        configs = {
            "neighborhoods": {
                "value_col": "time_overhead_hr_per_sqmi",
                "title": "LAPD Helicopter Activity by LA City Neighborhood",
                "subtitle": f"Hours of helicopter overhead per square mile ({args.year})",
                "legend_title": "Hours per sq mi",
                "output": f"neighborhoods_intensity_{args.year}{palette_suffix}.png",
                "k": 7,
            },
            "divisions": {
                "value_col": "time_overhead_hr_per_sqmi",
                "title": "LAPD Helicopter Activity by Division",
                "subtitle": f"Hours of helicopter overhead per square mile ({args.year})",
                "legend_title": "Hours per sq mi",
                "output": f"divisions_intensity_{args.year}{palette_suffix}.png",
                "k": 6,
            },
            "reporting_districts": {
                "value_col": "time_overhead_hr_per_sqmi",
                "title": "LAPD Helicopter Activity by Reporting District",
                "subtitle": f"Hours of helicopter overhead per square mile ({args.year})",
                "legend_title": "Hours per sq mi",
                "output": f"reporting_districts_intensity_{args.year}{palette_suffix}.png",
                "k": 7,
            },
            "h3": {
                "value_col": "time_overhead_hr",
                "title": "LAPD Helicopter Activity by Hexagonal Grid",
                "subtitle": f"Hours of helicopter overhead per ~1 mile hexagon ({args.year})",
                "legend_title": "Hours",
                "output": f"h3_intensity_{args.year}{palette_suffix}.png",
                "k": 7,
            },
        }
        
        config = configs[args.layer]
        
        print(f"\nGenerating {args.layer} map for {args.year}...")
        
        gdf = load_aggregate(args.layer, args.year)
        if gdf is None:
            return
        
        if config["value_col"] not in gdf.columns:
            print(f"⚠️  Column '{config['value_col']}' not found")
            return
        
        fig, ax = create_choropleth(
            gdf=gdf,
            value_col=config["value_col"],
            title=config["title"],
            subtitle=config["subtitle"],
            legend_title=config["legend_title"],
            k=config["k"],
            cmap_name=args.palette,
        )
        
        if fig is not None:
            output_path = VISUALS_DIR / config["output"]
            fig.savefig(output_path, dpi=300, bbox_inches='tight', facecolor='white')
            plt.close(fig)
            print(f"✓ Saved: {output_path}")


if __name__ == "__main__":
    main()

