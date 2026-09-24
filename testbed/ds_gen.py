import os
import subprocess
import pandas as pd
import json
import re
import csv
import json
import pandas as pd
import glob
from typing import List, Dict, Optional, Union
from pathlib import Path
import time
import ctypes
import sys
from typing import List, Dict, Optional
from pathlib import Path


def process_qlog_from_folder(folder_path, output_csv_path):
    """
    Finds the first .qlog file in a folder, processes it to extract network metrics,
    and saves the result to a CSV file.

    Args:
        folder_path (str): The path to the folder containing the .qlog file.
        output_csv_path (str): The desired path for the output CSV file.
    """
    
    # Check if the folder exists
    if not os.path.isdir(folder_path):
        print(f"Error: Folder '{folder_path}' does not exist.")
        return

    # Step 1: Find the original .qlog file
    input_qlog_path = None
    for filename in os.listdir(folder_path):
        if filename.endswith(".qlog") and filename != "pruned.qlog":
            input_qlog_path = os.path.join(folder_path, filename)
            break
            
    if not input_qlog_path:
        print(f"Error: No original .qlog file found in '{folder_path}'.")
        return

    print(f"Successfully found original qlog file: {input_qlog_path}")

    # Define temporary file paths
    pruned_file = os.path.join(folder_path, 'pruned.qlog')

    # Step 2: Delete old output files at the very beginning
    if os.path.exists(pruned_file):
        os.remove(pruned_file)
        print(f"Deleted old pruned file: {pruned_file}")

    if os.path.exists(output_csv_path):
        os.remove(output_csv_path)
        print(f"Deleted old output CSV: {output_csv_path}")

    # Step 3: Run the jq command to create the pruned file
    try:
        subprocess.run(
            f"""jq '.traces[0] | {{trace_id: .vantage_point.name, events: [.events[] | select(.name == "recovery:metrics_updated")]}}' "{input_qlog_path}" > "{pruned_file}"
            """,
            shell=True,
            check=True
        )
        print("Successfully created pruned file with jq.")
    except subprocess.CalledProcessError as e:
        print(f"Error running jq command: {e}")
        return
    except Exception as e:
        print(f"An unexpected error occurred: {e}")
        return

    # Step 4: Open the newly created pruned file and load the JSON data
    try:
        with open(pruned_file, 'r') as f:
            data = json.load(f)
    except json.JSONDecodeError:
        print(f"Error: The pruned file '{pruned_file}' is not valid JSON. Exiting.")
        return

    events = data.get('events', [])

    # Define the columns for the final CSV
    columns = [
        'time', 'cwnd', 'bytes_in_flight', 'ssthresh',
        'latest_rtt', 'min_rtt', 'smoothed_rtt', 'rtt_variance'
    ]

    # Step 5: Create a pandas DataFrame from the processed events
    processed_events = []
    for event in events:
        row = {'time': event.get('time')}
        row.update(event.get('data', {}))
        processed_events.append(row)

    df = pd.DataFrame(processed_events, columns=columns)

    # Step 6: Handle missing values and save the cleaned DataFrame to CSV
    df = df.ffill().fillna(0)
    df.to_csv(output_csv_path, index=False)

    print(f"Successfully processed data from '{input_qlog_path}'.")
    print(f"The output has been saved to '{output_csv_path}'.")
    if os.path.exists(pruned_file):
        os.remove(pruned_file)
    return output_csv_path

def parse_pfifo_stats_to_csv(log_file_path='router_stats.log', csv_file_path='pfifo_stats.csv'):
    """
    Reads a router statistics log file, finds entries for the 'pfifo' qdisc,
    parses them, and writes the extracted data to a CSV file.
    """
    if not os.path.exists(log_file_path):
        print(f"Error: Input file not found at '{log_file_path}'")
        return

    all_parsed_data = []
    with open(log_file_path, 'r') as f:
        # This section groups all lines that belong to a single timestamp entry.
        # This reliable logic is kept as is.
        log_entries = []
        current_entry = []
        for line in f:
            stripped_line = line.strip()
            if stripped_line.isdigit() and len(stripped_line) > 10:
                if current_entry:
                    log_entries.append(current_entry)
                current_entry = [stripped_line]
            elif stripped_line:
                current_entry.append(stripped_line)
        
        if current_entry:
            log_entries.append(current_entry)

    # --- This section is modified to handle the two-line pfifo stats ---

    # Regex to find the 'Sent ...' line and capture the relevant numbers
    sent_pattern = re.compile(r'Sent (\d+) bytes (\d+) pkt \(dropped (\d+), overlimits \d+ requeues \d+\)')
    
    # Regex to find the 'backlog ...' line and capture the relevant numbers
    backlog_pattern = re.compile(r'backlog (\d+)b (\d+)p requeues \d+')
    
    # NEW: Regex to extract the AQM name from qdisc lines
    qdisc_pattern = re.compile(r'qdisc (\w+) \d+:')

    for entry_lines in log_entries:
        # An entry should have at least 5 lines (timestamp, htb, htb_sent, pfifo, pfifo_sent)
        if len(entry_lines) < 5:
            continue

        for i, line in enumerate(entry_lines):
            # Find lines that start with 'qdisc' but NOT 'qdisc htb' (to skip the root htb)
            if "qdisc" in line and "qdisc htb" not in line:
                # Extract the AQM name from the qdisc line
                qdisc_match = qdisc_pattern.search(line)
                if not qdisc_match:
                    continue
                
                aqm_name = qdisc_match.group(1)
                
                # We need to make sure the next two lines exist to parse the stats
                if i + 2 < len(entry_lines):
                    sent_line = entry_lines[i + 1]
                    backlog_line = entry_lines[i + 2]

                    sent_match = sent_pattern.search(sent_line)
                    backlog_match = backlog_pattern.search(backlog_line)

                    if sent_match and backlog_match:
                        # Extract and convert to int
                        sent_bytes, sent_packets, dropped = map(int, sent_match.groups())
                        backlog_bytes, backlog_packets = map(int, backlog_match.groups())
                        
                        # Create the data row for the CSV with AQM name
                        row = {
                            'timestep': int(entry_lines[0]),
                            'aqm_name': aqm_name,
                            'sent bytes': sent_bytes,
                            'sent packets': sent_packets,
                            'dropped': dropped,
                            'backlog bytes': backlog_bytes,
                            'backlog packets': backlog_packets
                        }
                        all_parsed_data.append(row)
                        
                        # We've found and parsed the qdisc data for this timestamp,
                        # so we can break to the next timestamp
                        break
                
    if not all_parsed_data:
        print("Processing complete, but no valid qdisc data could be parsed.")
        return

    # This section writes the collected data to the CSV file
    with open(csv_file_path, 'w', newline='') as csvfile:
        headers = ['timestep', 'aqm_name', 'sent bytes', 'sent packets', 'dropped', 'backlog bytes', 'backlog packets']
        writer = csv.DictWriter(csvfile, fieldnames=headers)
        writer.writeheader()
        writer.writerows(all_parsed_data)
        
    print(f"✅ Success! Converted qdisc data from '{log_file_path}' to '{csv_file_path}'")
    return csv_file_path

def convert_voip_log_to_csv(log_file_path: str, csv_file_path: str) -> None:
    """
    Converts a space-separated log file into a CSV file,
    excluding specified columns and overwriting existing CSV files.
    Crucially, it swaps the positions of the first and second columns
    in the final CSV output.

    Args:
        log_file_path (str): The path to the input log file.
        csv_file_path (str): The path where the output CSV file will be saved.
    """
    try:
        # Check if the CSV file already exists and delete it
        if os.path.exists(csv_file_path):
            os.remove(csv_file_path)
            print(f"Existing CSV file '{csv_file_path}' deleted.")

        with open(log_file_path, 'r') as infile:
            lines = infile.readlines()

        if not lines:
            print(f"Error: Log file '{log_file_path}' is empty.")
            return

        # Define columns to exclude
        columns_to_exclude = ['Codec', 'Seg_Repl', 'Protocol']

        # Extract and clean headers from the first line
        # Use re.split to handle multiple spaces as a single delimiter
        raw_headers = re.split(r'\s{2,}', lines[0].strip())
        headers_initial = [h.strip().replace(' ', '_') for h in raw_headers if h.strip()]

        # Determine the indices of the columns to keep and their final header names (before swap)
        columns_to_keep_temp_indices = []
        final_headers_temp = []
        for i, header in enumerate(headers_initial):
            if header not in columns_to_exclude:
                final_headers_temp.append(header)
                columns_to_keep_temp_indices.append(i)

        # --- MODIFICATION START: Swap the first and second columns ---
        if len(final_headers_temp) >= 2:
            # Swap headers
            final_headers_temp[0], final_headers_temp[1] = final_headers_temp[1], final_headers_temp[0]
            # Swap corresponding indices (from original log file)
            columns_to_keep_temp_indices[0], columns_to_keep_temp_indices[1] = \
                columns_to_keep_temp_indices[1], columns_to_keep_temp_indices[0]
            print(f"Successfully swapped '{final_headers_temp[1]}' (original first) and '{final_headers_temp[0]}' (original second) columns.")
        else:
            print("Warning: Less than two columns remain after exclusion. Cannot perform column swap.")
        
        # Assign the (potentially swapped) lists to the final variables
        final_headers = final_headers_temp
        column_indices_to_keep = columns_to_keep_temp_indices
        # --- MODIFICATION END ---


        data_rows = []
        for line in lines[1:]: # Start from the second line for data
            # Skip empty lines
            if not line.strip():
                continue
            
            # Split by any whitespace, handling multiple spaces correctly
            values_full = line.strip().split()

            # Filter out values corresponding to the (potentially swapped) desired columns
            filtered_values = [values_full[i] for i in column_indices_to_keep if i < len(values_full)]
            data_rows.append(filtered_values)

        # Ensure that the number of headers matches the number of data points in each row
        if data_rows and len(final_headers) != len(data_rows[0]):
            print(f"Warning: Final header count ({len(final_headers)}) does not match first data row count ({len(data_rows[0])}). "
                  "This might lead to misaligned columns in the CSV. Please check log file format.")

        # Ensure the output directory exists
        output_dir = os.path.dirname(csv_file_path)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir)

        with open(csv_file_path, 'w', newline='') as outfile:
            writer = csv.writer(outfile)
            writer.writerow(final_headers) # Write the modified header row
            writer.writerows(data_rows)    # Write all filtered data rows

    except FileNotFoundError:
        print(f"Error: Log file '{log_file_path}' not found.")
    except Exception as e:
        print(f"An error occurred: {e}")

def process_qlog_files_from_folder(qlog_folder: str, output_csv_path: str) -> pd.DataFrame:
    """
    Process all qlog files in a specified folder and save the processed data as CSV.

    Args:
        qlog_folder: Path to the folder containing .qlog files
        output_csv_path: Path where to save the output CSV file

    Returns:
        pandas DataFrame with all extracted metrics
    """
    
    # Calculate time offset for converting steady clock to Unix time
    time_offset_us = calculate_current_time_offset()
    print(f"✓ Calculated time offset: {time_offset_us} µs")
    
    # Validate input folder
    if not os.path.exists(qlog_folder):
        raise ValueError(f"Folder does not exist: {qlog_folder}")
    
    if not os.path.isdir(qlog_folder):
        raise ValueError(f"Path is not a directory: {qlog_folder}")
    
    # Find all .qlog files in the folder
    qlog_pattern = os.path.join(qlog_folder, "*.qlog")
    qlog_files = glob.glob(qlog_pattern)
    
    if not qlog_files:
        raise ValueError(f"No .qlog files found in folder: {qlog_folder}")
    
    print(f"📁 Found {len(qlog_files)} .qlog files in {qlog_folder}:")
    for f in qlog_files:
        print(f"  - {os.path.basename(f)}")
    
    print("\n🚀 Processing qlog files...")
    
    # Process all files
    all_data = []
    
    for file_path in qlog_files:
        try:
            file_name = os.path.basename(file_path)
            
            # Extract data from single file
            file_data = _extract_single_file_metrics(file_path)
            if file_data:
                all_data.extend(file_data)
                print(f"✓ Processed {len(file_data)} events from {file_name}")
            else:
                print(f"✗ No data extracted from {file_name}")
                
        except Exception as e:
            print(f"✗ Error processing {file_path}: {e}")
            continue
    
    if not all_data:
        raise ValueError("No data extracted from any files")
    
    # Create DataFrame
    df = pd.DataFrame(all_data)
    
    # Sort by time
    df = df.sort_values('relative_time').reset_index(drop=True)
    
    # Fill missing values
    df = _fill_missing_values(df)
    
    # Convert steady clock timestamps to Unix timestamps (milliseconds)
    df['timestep'] = (df['relative_time'] + time_offset_us) // 1_000
    
    # Remove the temporary relative_time column
    df = df.drop('relative_time', axis=1)
    
    # Reorder columns to put timestep first
    cols = ['timestep'] + [col for col in df.columns if col != 'timestep']
    df = df[cols]
    
    print(f"\n✓ Created DataFrame with {len(df)} rows")
    print(f"✓ Time span: {(df['timestep'].max() - df['timestep'].min()) / 1000:.2f} seconds")
    print(f"✓ Absolute time range: {pd.to_datetime(df['timestep'].min(), unit='ms')} to {pd.to_datetime(df['timestep'].max(), unit='ms')}")
    print(f"✓ Files processed: {df['file_source'].nunique()}")
    print(f"✓ CCAs found: {df['congestion_control_algorithm'].unique()}")
    
    # Create output directory if it doesn't exist
    output_dir = os.path.dirname(output_csv_path)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir)
        print(f"✓ Created output directory: {output_dir}")
    
    # Save CSV
    try:
        df.to_csv(output_csv_path, index=False)
        print(f"✓ Saved dataset to: {output_csv_path}")
    except Exception as e:
        raise ValueError(f"Error saving CSV to {output_csv_path}: {e}")
    
    # Show sample of the data
    print(f"\n📋 Sample of processed data:")
    sample_cols = ['timestep', 'current_cwnd', 'bytes_in_flight', 'latest_rtt',
                  'congestion_control_algorithm', 'file_source']
    available_cols = [col for col in sample_cols if col in df.columns]
    print(df[available_cols].head(10).to_string())
    
    return df

def calculate_current_time_offset():
    """
    Calculate the current offset between steady clock and Unix time.
    WARNING: This should ideally be run on the same system that generated 
    your qlog file, and close to the time when the logs were recorded.
    
    Returns:
        Offset in microseconds to convert steady timestamps to Unix timestamps
    """
    if sys.platform == "linux":
        # Use clock_gettime for better precision on Linux
        CLOCK_MONOTONIC = 1
        CLOCK_REALTIME = 0
        
        class timespec(ctypes.Structure):
            _fields_ = [("tv_sec", ctypes.c_long), ("tv_nsec", ctypes.c_long)]
        
        try:
            librt = ctypes.CDLL("librt.so.1", use_errno=True)
            clock_gettime = librt.clock_gettime
            clock_gettime.argtypes = [ctypes.c_int, ctypes.POINTER(timespec)]
            
            steady_ts = timespec()
            system_ts = timespec()
            
            # Get both times as close together as possible
            clock_gettime(CLOCK_MONOTONIC, ctypes.byref(steady_ts))
            clock_gettime(CLOCK_REALTIME, ctypes.byref(system_ts))
            
            steady_us = steady_ts.tv_sec * 1_000_000 + steady_ts.tv_nsec // 1000
            system_us = system_ts.tv_sec * 1_000_000 + system_ts.tv_nsec // 1000
            
        except Exception:
            # Fallback if librt access fails
            steady_us = int(time.perf_counter() * 1_000_000)
            system_us = int(time.time() * 1_000_000)
            
    else:
        # Fallback for other platforms (less precise)
        steady_us = int(time.perf_counter() * 1_000_000)
        system_us = int(time.time() * 1_000_000)
    
    offset = system_us - steady_us
    return offset

def steady_to_unix_microseconds(steady_timestamp_us, offset_us):
    """
    Convert steady clock timestamp (microseconds) to Unix epoch timestamp (microseconds)
    
    Args:
        steady_timestamp_us: Timestamp from steady clock in microseconds (from your qlog)
        offset_us: Offset between system time and steady time in microseconds
    
    Returns:
        Unix timestamp in microseconds
    """
    return steady_timestamp_us + offset_us

def _extract_single_file_metrics(file_path: str) -> List[Dict]:
    """Extract metrics from a single qlog file."""

    with open(file_path, 'r') as file:
        data = json.load(file)

    if 'traces' not in data or not data['traces']:
        return []

    trace = data['traces'][0]
    events = trace.get('events', [])

    # Extract CCA
    cca = _extract_cca_from_events(events)
    if not cca:
        cca = 'unknown'

    file_data = []
    file_name = os.path.basename(file_path)

    # Track current values for forward filling
    current_values = {
        'current_cwnd': None,
        'bytes_in_flight': None,
        'latest_rtt': None,
        'smoothed_rtt': None,
        'min_rtt': None
    }

    for event in events:
        if len(event) < 4:
            continue

        relative_time = int(event[0])
        category = event[1]
        event_type = event[2]
        event_data = event[3]

        if not isinstance(event_data, dict):
            continue

        # Initialize row data
        row_data = {
            'timestep': None,  # Will be set after conversion
            'current_cwnd': None,
            'bytes_in_flight': None,
            'latest_rtt': None,
            'smoothed_rtt': None,
            'min_rtt': None,
            'congestion_control_algorithm': cca,
            'file_source': file_name,
            'relative_time': relative_time  # Temporary, will be removed later
        }

        data_extracted = False

        # Extract congestion metrics
        if (category == "metric_update" and
            event_type == "congestion_metric_update"):

            if 'current_cwnd' in event_data:
                row_data['current_cwnd'] = event_data['current_cwnd']
                current_values['current_cwnd'] = event_data['current_cwnd']
                data_extracted = True

            if 'bytes_in_flight' in event_data:
                row_data['bytes_in_flight'] = event_data['bytes_in_flight']
                current_values['bytes_in_flight'] = event_data['bytes_in_flight']
                data_extracted = True

        # Extract RTT metrics
        elif (category == "recovery" and
              event_type == "metric_update"):

            if 'latest_rtt' in event_data:
                row_data['latest_rtt'] = event_data['latest_rtt']
                current_values['latest_rtt'] = event_data['latest_rtt']
                data_extracted = True

            if 'smoothed_rtt' in event_data:
                row_data['smoothed_rtt'] = event_data['smoothed_rtt']
                current_values['smoothed_rtt'] = event_data['smoothed_rtt']
                data_extracted = True

            if 'min_rtt' in event_data:
                row_data['min_rtt'] = event_data['min_rtt']
                current_values['min_rtt'] = event_data['min_rtt']
                data_extracted = True

        # Only add row if we extracted some metric data
        if data_extracted:
            # Forward fill missing values in this row with current values
            for key in current_values:
                if row_data[key] is None:
                    row_data[key] = current_values[key]

            file_data.append(row_data)

    return file_data

def _extract_cca_from_events(events: List) -> Optional[str]:
    """Extract CCA from events list."""

    for event in events:
        if len(event) >= 4:
            category = event[1]
            event_type = event[2]
            event_data = event[3]

            if (category == "transport" and
                event_type == "transport_state_update" and
                isinstance(event_data, dict) and
                "update" in event_data):

                update_text = event_data["update"]

                if "CCA set to" in update_text:
                    match = re.search(r"CCA set to (\w+)", update_text)
                    if match:
                        return match.group(1)

    return None

def _fill_missing_values(df: pd.DataFrame) -> pd.DataFrame:
    """Fill missing values in DataFrame."""

    metric_cols = ['current_cwnd', 'bytes_in_flight', 'latest_rtt', 'smoothed_rtt', 'min_rtt']

    for col in metric_cols:
        if col in df.columns:
            # Fill initial NaN values with 0
            first_valid_idx = df[col].first_valid_index()
            if first_valid_idx is not None and first_valid_idx > 0:
                df.loc[:first_valid_idx-1, col] = 0
            elif first_valid_idx is None:
                df[col] = 0

            # Forward fill remaining missing values
            df[col] = df[col].fillna(method='ffill')
            df[col] = df[col].fillna(0)

    return df


def merge_client_data(folder_path, output_filename, time_resolution_ms=10, duration_seconds=100, exclude_columns=None):
    """
    Merges specific client CSV files into a single DataFrame with configurable time resolution.
    Now starts from the first timestamp and limits to specified duration.

    Args:
        folder_path (str): The path to the folder containing the CSV files.
        output_filename (str): The name of the output CSV file to save the merged data.
        time_resolution_ms (int): Time resolution in milliseconds (default: 10ms).
        duration_seconds (int): Duration in seconds from first timestamp (default: 100s).
        exclude_columns (list): List of column names to exclude from the final CSV.
                               If None, uses default exclusion list.
    """
    
    # Default columns to exclude
    if exclude_columns is None:
        exclude_columns = [
            'file_source',
            'video_trans_lll_file_source',
            'video_trans_vod_file_source',
            'player_stats_lll_FPS',
            'player_stats_vod_FPS',
            'player_stats_lll_Seg_Dur',
            'player_stats_vod_Seg_Dur'
        ]
    # 1. Identify relevant files (updated list)
    specified_files = ['router.csv', 'bulk_trans.csv', 'player_stats_client_vod.csv', 
                      'player_stats_client_lll.csv', 'video_trans_vod.csv', 'video_trans_lll.csv', 'bandwidth_trace_with_timestamps.csv']
    file_list = os.listdir(folder_path)
    client_files = [f for f in file_list if f in specified_files]

    if not client_files:
        print(f"No relevant CSV files found in {folder_path}")
        return

    processed_dfs = []

    # 2. Load and preprocess data with time indexing
    for file_name in client_files:
        file_path = os.path.join(folder_path, file_name)
        try:
            df = pd.read_csv(file_path)

            # Extract identifier based on filename
            if file_name == 'router.csv':
                identifier = 'router'
            elif file_name == 'bulk_trans.csv':
                identifier = 'bulk_trans'
            elif 'vod' in file_name:
                if 'player_stats' in file_name:
                    identifier = 'player_stats_vod'
                elif 'video_trans' in file_name:
                    identifier = 'video_trans_vod'
                else:
                    identifier = 'vod'
            elif 'lll' in file_name:
                if 'player_stats' in file_name:
                    identifier = 'player_stats_lll'
                elif 'video_trans' in file_name:
                    identifier = 'video_trans_lll'
                else:
                    identifier = 'lll'
            elif file_name == 'bandwidth_trace_with_timestamps.csv':  # ADDED THIS CASE
                identifier = 'bw_trace'
            else:
                print(f"Warning: Could not extract identifier from {file_name}")
                continue

            # Debug: Print first few rows and column info
            print(f"\nProcessing {file_name}:")
            print(f"  Original shape: {df.shape}")
            print(f"  First column name: '{df.columns[0]}'")
            print(f"  First few values of first column: {df.iloc[:5, 0].tolist()}")
            
            # Rename the first column to 'timestamp' and convert to datetime
            df = df.rename(columns={df.columns[0]: 'timestamp'})
            
            # Debug: Check timestamp values before conversion
            print(f"  Timestamp values before conversion: {df['timestamp'].head().tolist()}")
            
            # Convert to datetime - handle potential issues
            try:
                df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
            except Exception as e:
                print(f"  Error converting timestamps in {file_name}: {e}")
                # Try alternative conversion methods
                try:
                    df['timestamp'] = pd.to_datetime(df['timestamp'])
                except:
                    print(f"  Could not convert timestamps in {file_name}, skipping file")
                    continue
            
            print(f"  Timestamp range: {df['timestamp'].min()} to {df['timestamp'].max()}")
            print(f"  Unique timestamps: {df['timestamp'].nunique()}, Total rows: {len(df)}")

            # Set 'timestamp' as the index
            df = df.set_index('timestamp')
            
            # Handle duplicate timestamps by keeping the last occurrence
            if df.index.duplicated().any():
                print(f"  WARNING: Found {df.index.duplicated().sum()} duplicate timestamps in {file_name}, keeping last occurrence")
                df = df[~df.index.duplicated(keep='last')]
            else:
                print(f"  No duplicate timestamps found in {file_name}")
                
            print(f"  Final shape after processing: {df.shape}")

            # Rename other columns by prepending identifier
            new_columns = {}
            for col in df.columns:
                if col not in ['timestamp']:
                    new_columns[col] = f'{identifier}_{col}'
            df = df.rename(columns=new_columns)

            # Add identifier column after renaming
            df['file_source'] = identifier

            processed_dfs.append(df)

        except Exception as e:
            print(f"Error processing file {file_name}: {e}")
            continue

    if not processed_dfs:
        print("No DataFrames were successfully processed.")
        return

    # 3. Find the earliest timestamp across all datasets
    min_timestamp = min(df.index.min() for df in processed_dfs)
    
    # Calculate the end timestamp (first timestamp + duration_seconds)
    max_timestamp = min_timestamp + pd.Timedelta(seconds=duration_seconds)

    # Filter all dataframes to only include data within the time window
    filtered_dfs = []
    for df in processed_dfs:
        # Filter to only include rows within the time window
        filtered_df = df[(df.index >= min_timestamp) & (df.index <= max_timestamp)]
        filtered_dfs.append(filtered_df)
        print(f"  Filtered from {len(df)} to {len(filtered_df)} rows (within {duration_seconds}s window)")

    # 4. Create time chunks starting from first timestamp
    freq_str = f'{time_resolution_ms}ms'
    new_index = pd.date_range(start=min_timestamp, end=max_timestamp, freq=freq_str)

    print(f"\nCreating {time_resolution_ms}ms time chunks...")
    print(f"Start time: {min_timestamp}")
    print(f"End time: {max_timestamp}")
    print(f"Duration: {duration_seconds} seconds")
    print(f"Total time chunks: {len(new_index)}")
    print(f"Expected chunks: {int(duration_seconds * 1000 / time_resolution_ms)}")

    # Reindex each DataFrame to the new index using the nearest method
    reindexed_dfs = [df.reindex(new_index, method='nearest') for df in filtered_dfs]

    # 5. Merge resampled data
    # Initialize the merged DataFrame with the first DataFrame
    merged_df = reindexed_dfs[0]

    # Iterate through the remaining DataFrames and merge
    for i in range(1, len(reindexed_dfs)):
        # Drop the 'file_source' column from the right DataFrame before merging
        if 'file_source' in reindexed_dfs[i].columns:
            right_df = reindexed_dfs[i].drop(columns=['file_source'])
        else:
            right_df = reindexed_dfs[i]

        # Use the file_source from the original processed_dfs for suffix
        source_suffix = processed_dfs[i]['file_source'].iloc[0] if 'file_source' in processed_dfs[i].columns else f'source_{i}'

        merged_df = pd.merge(merged_df, right_df, left_index=True, right_index=True, 
                           how='outer', suffixes=('', f'_{source_suffix}'))

    # 6. Handle missing values
    # Handle missing values using forward fill
    merged_df_filled = merged_df.fillna(method='ffill')

    # 7. Remove unwanted columns and save the merged data
    try:
        # Reset index to make timestamp a regular column instead of index
        merged_df_final = merged_df_filled.reset_index()
        merged_df_final = merged_df_final.rename(columns={'timestamp': 'timestamp_ms'})
        
        # Remove specified columns
        columns_to_drop = [col for col in exclude_columns if col in merged_df_final.columns]
        if columns_to_drop:
            print(f"\nRemoving columns: {columns_to_drop}")
            merged_df_final = merged_df_final.drop(columns=columns_to_drop)
        
        # Check for any columns that were in exclude list but not found
        missing_columns = [col for col in exclude_columns if col not in merged_df_filled.columns and col != 'timestamp']
        if missing_columns:
            print(f"Note: These columns were not found in data: {missing_columns}")
        
        merged_df_final.to_csv(output_filename, index=False)  # index=False since we reset it
        print(f"\nMerged data saved successfully to {output_filename}")
        
        # Print column summary for verification
        print(f"\nColumns in final merged dataset:")
        for i, col in enumerate(merged_df_final.columns):
            print(f"  {i+1}. {col}")
            
        print(f"\nDataset info:")
        print(f"  - Time resolution: {time_resolution_ms}ms")
        print(f"  - Duration: {duration_seconds} seconds")
        print(f"  - Start time: {min_timestamp}")
        print(f"  - End time: {max_timestamp}")
        print(f"  - Total rows: {len(merged_df_final)}")
        print(f"  - Total columns: {len(merged_df_final.columns)}")
        print(f"  - Excluded columns: {len(columns_to_drop)}")
            
    except Exception as e:
        print(f"Error saving merged data to {output_filename}: {e}")

def batch_process_all_runs(output_base_folder, final_output_folder, time_resolution_ms=10, duration_seconds=100):
    """
    Processes all nested data folders in the output directory structure.
    
    Structure expected:
    output_base_folder/
    ├── R1/
    │   ├── 2025-09-21-15-44-47/
    │   ├── 2025-09-21-16-30-12/
    │   └── ...
    ├── R2/
    │   ├── 2025-09-21-15-45-23/
    │   └── ...
    └── ...
    
    Args:
        output_base_folder (str): Path to the main output folder containing R1, R2, etc.
        final_output_folder (str): Path where all final CSVs will be collected
        time_resolution_ms (int): Time resolution in milliseconds (default: 10ms)
        duration_seconds (int): Duration in seconds from first timestamp (default: 100s)
    """
    
    import os
    import glob
    from pathlib import Path
    
    # Create final output folder if it doesn't exist
    os.makedirs(final_output_folder, exist_ok=True)
    print(f"Final output folder: {final_output_folder}")
    
    # Find all R folders (R1, R2, etc.)
    r_folders = glob.glob(os.path.join(output_base_folder, "R*"))
    r_folders.sort()  # Sort to process in order
    
    if not r_folders:
        print(f"No R* folders found in {output_base_folder}")
        return
    
    print(f"Found {len(r_folders)} run folders: {[os.path.basename(f) for f in r_folders]}")
    
    total_processed = 0
    failed_folders = []
    
    # Process each R folder
    for r_folder in r_folders:
        r_name = os.path.basename(r_folder)
        print(f"\n{'='*50}")
        print(f"Processing run folder: {r_name}")
        print(f"{'='*50}")
        
        # Find all timestamp folders within this R folder
        timestamp_folders = [f for f in os.listdir(r_folder) 
                           if os.path.isdir(os.path.join(r_folder, f)) and 
                           f.replace('-', '').replace(':', '').replace(' ', '').isdigit() == False and 
                           len(f) > 10]  # Basic check for timestamp format
        
        # More robust timestamp folder detection
        timestamp_folders = []
        for item in os.listdir(r_folder):
            item_path = os.path.join(r_folder, item)
            if os.path.isdir(item_path):
                # Check if it looks like a timestamp (contains dashes and numbers)
                if '-' in item and any(c.isdigit() for c in item):
                    timestamp_folders.append(item)
        
        timestamp_folders.sort()
        
        if not timestamp_folders:
            print(f"  No timestamp folders found in {r_folder}")
            continue
            
        print(f"  Found {len(timestamp_folders)} timestamp folders: {timestamp_folders}")
        
        # Process each timestamp folder
        for timestamp_folder in timestamp_folders:
            folder_to_check = os.path.join(r_folder, timestamp_folder)
            print(f"\n  Processing: {r_name}/{timestamp_folder}")
            
            try:
                # Process this folder
                success = process_single_folder(folder_to_check, time_resolution_ms, duration_seconds)
                
                if success:
                    # Copy the final.csv to the collection folder with new name
                    source_csv = os.path.join(folder_to_check, "data", "final.csv")
                    destination_csv = os.path.join(final_output_folder, f"final_{r_name}_{timestamp_folder}.csv")
                    
                    if os.path.exists(source_csv):
                        import shutil
                        shutil.copy2(source_csv, destination_csv)
                        print(f"    ✓ Copied to: final_{r_name}_{timestamp_folder}.csv")
                        total_processed += 1
                    else:
                        print(f"    ✗ Warning: final.csv not found at {source_csv}")
                        failed_folders.append(f"{r_name}/{timestamp_folder}")
                else:
                    failed_folders.append(f"{r_name}/{timestamp_folder}")
                    
            except Exception as e:
                print(f"    ✗ Error processing {r_name}/{timestamp_folder}: {e}")
                failed_folders.append(f"{r_name}/{timestamp_folder}")
                continue
    
    # Summary
    print(f"\n{'='*60}")
    print(f"BATCH PROCESSING COMPLETE")
    print(f"{'='*60}")
    print(f"Total folders processed successfully: {total_processed}")
    print(f"Failed folders: {len(failed_folders)}")
    
    if failed_folders:
        print(f"\nFailed folders:")
        for folder in failed_folders:
            print(f"  - {folder}")
    
    print(f"\nAll final CSVs saved to: {final_output_folder}")
    
    # List all created files
    created_files = glob.glob(os.path.join(final_output_folder, "final_*.csv"))
    print(f"\nCreated files ({len(created_files)}):")
    for file in sorted(created_files):
        print(f"  - {os.path.basename(file)}")

def process_single_folder(folder_to_check, time_resolution_ms=10, duration_seconds=100):
    """
    Processes a single timestamp folder and creates the final.csv
    
    Args:
        folder_to_check (str): Path to the folder containing the data
        time_resolution_ms (int): Time resolution in milliseconds
        duration_seconds (int): Duration in seconds from first timestamp
        
    Returns:
        bool: True if successful, False otherwise
    """
    
    try:
        print(f"    Processing folder: {folder_to_check}")
        
        # Check if required source files exist
        required_files = [
            "router.log",
            "files/vod_client/logDownload.txt", 
            "files/live_client/logDownload.txt"
        ]
        
        required_dirs = [
            "qlog",
            "qloglll"
        ]
        
        missing_items = []
        for file in required_files:
            if not os.path.exists(os.path.join(folder_to_check, file)):
                missing_items.append(file)
        
        for dir in required_dirs:
            if not os.path.exists(os.path.join(folder_to_check, dir)):
                missing_items.append(dir)
        
        if missing_items:
            print(f"    ✗ Missing required files/folders: {missing_items}")
            return False
        
        # Create data directory
        data_dir = os.path.join(folder_to_check, "data")
        os.makedirs(data_dir, exist_ok=True)
        
        print("    Step 1: Processing router logs...")
        parse_pfifo_stats_to_csv(
            os.path.join(folder_to_check, "router.log"), 
            os.path.join(data_dir, "router.csv")
        )
        
        print("    Step 2: Processing bulk transport qlog...")
        process_qlog_from_folder(
            folder_to_check, 
            os.path.join(data_dir, "bulk_trans.csv")
        )
        
        print("    Step 3: Processing VoD client stats...")
        convert_voip_log_to_csv(
            os.path.join(folder_to_check, "files/vod_client/logDownload.txt"), 
            os.path.join(data_dir, "player_stats_client_vod.csv")
        )
        
        print("    Step 4: Processing live client stats...")
        convert_voip_log_to_csv(
            os.path.join(folder_to_check, "files/live_client/logDownload.txt"), 
            os.path.join(data_dir, "player_stats_client_lll.csv")
        )
        
        print("    Step 5: Processing VoD transport qlogs...")
        process_qlog_files_from_folder(
            os.path.join(folder_to_check, "qlog"), 
            os.path.join(data_dir, "video_trans_vod.csv")
        )
        
        print("    Step 6: Processing live transport qlogs...")
        process_qlog_files_from_folder(
            os.path.join(folder_to_check, "qloglll"), 
            os.path.join(data_dir, "video_trans_lll.csv")
        )

        print("    Step 6.5: Copying bandwidth trace to data folder...")
        # Copy bandwidth trace file from parent folder to data folder
        bw_trace_source = os.path.join(folder_to_check, "bandwidth_trace_with_timestamps.csv")
        bw_trace_dest = os.path.join(data_dir, "bandwidth_trace_with_timestamps.csv")

        if os.path.exists(bw_trace_source):
            import shutil
            shutil.copy2(bw_trace_source, bw_trace_dest)
            print(f"    ✓ Copied bandwidth trace file")
        else:
            print(f"    ✗ Warning: bandwidth_trace_with_timestamps.csv not found in {folder_to_check}")
                
        print("    Step 7: Merging all data...")
        merge_client_data(
            data_dir, 
            os.path.join(data_dir, "final.csv"),
            time_resolution_ms=time_resolution_ms,
            duration_seconds=duration_seconds
        )
        
        # Verify final.csv was created
        final_csv_path = os.path.join(data_dir, "final.csv")
        if os.path.exists(final_csv_path):
            print(f"    ✓ Successfully created final.csv")
            return True
        else:
            print(f"    ✗ Failed to create final.csv")
            return False
            
    except Exception as e:
        print(f"    ✗ Error in process_single_folder: {e}")
        return False


batch_process_all_runs("output", "final_csvs", time_resolution_ms=10, duration_seconds=100)
