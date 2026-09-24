from mininet.topo import Topo
from mininet.link import TCLink
from mininet.node import Controller
from mininet.net import Mininet
from mininet.log import setLogLevel, info, error, lg
from mininet.util import dumpNodeConnections
from mininet.cli import CLI
from subprocess import Popen, PIPE
from time import sleep
from argparse import ArgumentParser
import subprocess
import sys
import os
from subprocess import *
import pandas as pd
from os import listdir
from os.path import isfile, join
import datetime
from random import randint
import io
import json
import threading
from threading import Thread
import time


# parse arguments 
# Locations of the sibling components, resolved relative to this file so the
# testbed works from any checkout location. Set the environment variables to
# override them if you keep a component somewhere else.
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
GODASH_VOD_BIN = os.environ.get("GODASH_VOD_BIN", os.path.join(REPO_ROOT, "godash-vod", "godash"))
GODASH_LLL_BIN = os.environ.get("GODASH_LLL_BIN", os.path.join(REPO_ROOT, "godash-lll", "godash"))
GODASH_VOD_CERT_DIR = os.path.join(os.path.dirname(GODASH_VOD_BIN), "http", "certs")
GODASH_LLL_CERT_DIR = os.path.join(os.path.dirname(GODASH_LLL_BIN), "http", "certs")
HQ_BIN = os.environ.get("HQ_BIN", os.path.join(REPO_ROOT, "vcpkg", "installed", "x64-linux", "tools", "proxygen", "hq"))
AIOQUIC_DIR = os.environ.get("AIOQUIC_DIR", os.path.join(REPO_ROOT, "aioquic"))
AIOQUIC_PYTHON = os.path.join(AIOQUIC_DIR, "env", "bin", "python3")

parser = ArgumentParser(description="Seeing Through the Stack: low-latency live streaming testbed")
parser.add_argument('--bw-net', '-b', dest="bw_net", type=float, action="store", help="Bandwidth of bottleneck link", required=True)
parser.add_argument('--delay', dest="delay", type=float, help="Delay in milliseconds of bottleneck link", default=10)
parser.add_argument('--numruns', dest="numruns", help="Number of times experiment will be repeated, based on number of trace files in the 'traces' folder", default=1)
parser.add_argument('--voipclients', dest="voipclients", help="number of voip clients", default=0)
parser.add_argument('--videoclients', dest="videoclients", help="number of video clients", default=2)
parser.add_argument('--bulkclients',dest="bulkclients", help="number of bulk transfer clients", default=0)
parser.add_argument('--tm', dest="transport_mode", default="tcp", help="Transport mode (TCP - HTTP/HTTP2 or QUIC - HTTPS)")
parser.add_argument('--duration', dest="duration", help="Duration of experiment (in seconds.)", default=0)
parser.add_argument('--bwKPI', dest="bwKPI", default="DL_bitrate", help="Name of the column indicating throughput")
parser.add_argument('--debug', dest="debug", help="print output of goDASH to the log file", default="on")
parser.add_argument('--terminalPrint', dest="terminalPrint", help="print output of goDASH to the terminal screen", default="on")
parser.add_argument('--server', dest="serverType", help="Choice of Web server - WSGI (Caddy and QUIC) or ASGI (Hypercorn)", default="WSGI")
parser.add_argument('--collaborative', dest="collaborative", help="run network in collaborative mode", default="off")
parser.add_argument('--cli', dest="cliBoolean", help="stop mininet and enter cli (command line interface)", default="off")
parser.add_argument('--abralgorithm', dest='abralgorithm', help="DASH algorithms (conventional|elastic|progressive|logistic|average|geometric|exponential|arbiter|bba)", default="conventional")
parser.add_argument('--maxbuffer', dest='maxbuffer', help="maximum buffer size of streaming clients", default=60)
parser.add_argument('--aqmalgorithm', dest='aqmalgorithm', help="AQM algorithms (pfifo|red|codel)", default='pfifo')
parser.add_argument('--ccalgorithm', dest='ccalgorithm', help="CC algorithms (newreno|cubic|bbr|none)", default="newreno")
parser.add_argument('--abralgorithmlll', dest='abralgorithmlll', help="DASH algorithms (conventional|elastic|progressive|logistic|average|geometric|exponential|arbiter|bba)", default="lol")
args = parser.parse_args()

# output folder structure
output_folder_name = "/output"
config_folder_name = "/config"
log_folder_name = "/files"

# URLs to MDP files (only select the 'main' MDP for now)
if args.transport_mode == "quic":
    urls = ["https://www.godashbed.org:4444/tos_4sec_main/x264/tearsofsteel/DASH_Files/main/tearsofsteel_enc_x264_dash.mpd", "https://www.godashbed.org:4444/bbb_2sec_main/x264/bbb/DASH_Files/main/bbb_enc_x264_dash.mpd"]
else:
    urls = ["http://10.0.0.1:8080/tos_4sec_main/x264/tearsofsteel/DASH_Files/main/tearsofsteel_enc_x264_dash.mpd", "http://10.0.0.1:8080/bbb_2sec_main/x264/bbb/DASH_Files/main/bbb_enc_x264_dash.mpd"]

# functions for reading/writing to files
def clean_up(voip_host):
    # clean up the main testbed folder if the script stops abruptly
    voip_host.popen("rm voipclients")

def create_dict_from_json(config_file):
    # create a dictionary from the default config file
    with open(config_file) as json_file:
        test_dict = json.load(json_file)
    return test_dict

def create_dict(config_file):
    # lets read in the original config file and create a dictionary we can use
    dict = {}
    # open the original config file
    with io.open(config_file, encoding='utf-8-sig') as fp:
        # read line by line
        line = fp.readline().strip()
        while line:
            # do not split around the brackets
            if line != "{" and line != "}":
                # split around the colon, but not the colon in http :)
                key, val = line.split(' : ')
                key = key.strip()
                val = val.strip()
                dict[key] = val
                line = fp.readline().strip()
            else:
                # otherwise, just read the line
                line = fp.readline().strip()

    # return the dictionary
    return dict

def modify_dict(_dict, i, run, **params):
    if i == 2: 
        for k, v in _dict.items():
            # changed for testbed v2
            # if k == "storeDash":
            if k == "outputFolder":
                _dict[k] = params["client_name"]
            elif k == "logFile":
                _dict[k] = str(str(v)[:8]+"_client"+str(i))
            elif k == "terminalPrint":
                _dict[k] = args.terminalPrint
            elif k == "debug":
                _dict[k] = args.debug
            elif k == "serveraddr":
                _dict[k] = args.collaborative
            elif k == "adapt":
                _dict[k] = str(args.abralgorithm)
            elif k =="maxBuffer":
                _dict[k] = 60
            elif k == "storeDash":
                if args.collaborative == "on":
                    _dict[k] = args.collaborative
                else:
                    _dict[k] = str(v)
            elif k == "streamDuration":
                _dict[k] = 200
            elif k == "quic":
                if args.transport_mode == "quic":
                    _dict[k] = "on"
                else:
                    _dict[k] = "off"
            elif k == "url":
                _dict[k] = "https://www.godashbed.org:4444/tos_4sec_main/x264/tearsofsteel/DASH_Files/main/tearsofsteel_enc_x264_dash.mpd"
            elif k == "getHeaders":
                if v != "off":
                    getHeaders = True
        fout = params["config_folder"]+params["client_config"]
        # print(params["config_folder"])
        with open(fout, 'w') as json_file:
            json.dump(_dict, json_file)
    elif i == 3:
        for k, v in _dict.items():
            # changed for testbed v2
            # if k == "storeDash":
            if k == "outputFolder":
                _dict[k] = params["client_name"]
            elif k == "logFile":
                _dict[k] = str(str(v)[:8]+"_client"+str(i))
            elif k == "terminalPrint":
                _dict[k] = args.terminalPrint
            elif k == "debug":
                _dict[k] = args.debug
            elif k == "serveraddr":
                _dict[k] = args.collaborative
            elif k == "adapt":
                _dict[k] = str(args.abralgorithmlll)
            elif k =="maxBuffer":
                _dict[k] = 6
            elif k == "storeDash":
                if args.collaborative == "on":
                    _dict[k] = args.collaborative
                else:
                    _dict[k] = str(v)
            elif k == "streamDuration":
                _dict[k] = 175
            elif k == "quic":
                if args.transport_mode == "quic":
                    _dict[k] = "on"
                else:
                    _dict[k] = "off"
            elif k == "url":
                _dict[k] = "https://www.godashbed2.org:4444/bbb_2sec_main/x264/bbb/DASH_Files/main/bbb_enc_x264_dash.mpd"
            elif k == "getHeaders":
                if v != "off":
                    getHeaders = True
        fout = params["config_folder"]+params["client_config"]
        # print(params["config_folder"])
        with open(fout, 'w') as json_file:
            json.dump(_dict, json_file)

# ===== MODIFIED FUNCTION =====
def readCsvThr(file_path):
    # Read the ENTIRE CSV file with all columns
    pdf_full = pd.read_csv(file_path)
    
    # Also read just the bandwidth column for the time_bw_array
    pdf = pd.read_csv(file_path, usecols=[args.bwKPI])
    time_interval = 1000
    time_bw_array = []
    for index, row in pdf.iterrows():
        time_bw_array.append([time_interval, row[args.bwKPI]])
    m_time_bw_array = modify_zero_thr2(time_bw_array)

    # Return both the bandwidth array AND the full dataframe
    return m_time_bw_array, pdf_full
# ===== END MODIFIED FUNCTION =====

def modify_zero_thr2(bw_array):
    zero_array = []
    for i in range(len(bw_array)):
        if bw_array[i][1] <= 1:
            zero_array.append(bw_array[i][1])
        else:
            len_z_a = len(zero_array)
            diff = 0
            if len_z_a > 0:
                one_packet_zero_range_kbit = ((1500*8)/1000.0)/len_z_a
                if one_packet_zero_range_kbit < 10:
                    diff = 1 - one_packet_zero_range_kbit
                    one_packet_zero_range_kbit = 1
                for j in range(1, len_z_a+1):
                    bw_array[i-j][1] = one_packet_zero_range_kbit
                sum_val = (len_z_a*one_packet_zero_range_kbit
                           - sum(zero_array)) + diff*len_z_a
                #print sum_val
                zero_array = []
                bw_array[i][1] = bw_array[i][1] - sum_val
                if bw_array[i][1] <= 1:
                    zero_array.append(bw_array[i][1])
    return bw_array

# ===== MODIFIED CLASS =====
class ThrottleLink:
    def __init__(self):
        self._running = True
        self._stop_me = False

    def terminate(self):
        self._running = False
        self._stop_me = True

    def run(self, bw_a, full_df=None, output_csv_path=None):
        print("Throttling the link")
        
        # Initialize the output CSV file with headers if we have the dataframe
        if full_df is not None and output_csv_path is not None:
            # Create a new dataframe with 'time' as the first column
            output_df = pd.DataFrame(columns=['time'] + list(full_df.columns))
            # Save empty dataframe with headers
            output_df.to_csv(output_csv_path, index=False)
        
        for i in range(len(bw_a)):
            print("BW: " + str(bw_a[i][1]))
            
            # Set the bandwidth
            os.system("tc class change dev s1-eth1 parent 1:0 classid 1:1 htb rate %fkbit ceil %fkbit" %(bw_a[i][1], bw_a[i][1]))
            
            # Save the corresponding row from the original CSV with timestamp
            if full_df is not None and output_csv_path is not None and i < len(full_df):
                # Get current timestamp (seconds since epoch with milliseconds)
                current_time = int(time.time() * 1000)
                
                # Get the row from the original dataframe
                row_data = full_df.iloc[i].copy()
                
                # Create a new series with 'time' as first element
                new_row = pd.Series({'time': current_time})
                # Append the rest of the original row data
                new_row = pd.concat([new_row, row_data])
                
                # Append to CSV file
                new_row.to_frame().T.to_csv(output_csv_path, mode='a', header=False, index=False)
            
            if self._stop_me:
                return
            else:
                sleep(bw_a[i][0]/1000)
# ===== END MODIFIED CLASS =====

def video_clients_completed(processes):
    for p in processes:
        if p.cmd('wait', p.lastPid) != 0:
            print("Client at " + str(p) + " has completed streaming")
            continue
    return

def start_video_clients(num_video, algorithm, net, run, **params):
    processes = []
    print("Starting video clients:")
    print("- Client 2: VoD streaming")
    print("- Client 3: Live/Low-latency streaming")
    
    for i in range(2, 2+int(num_video)):
        temp_host = net.getNodeByName('h%d' % i)
        
        # Determine client type for folder naming
        if i == 2:
            client_name = "vod_client/"
        elif i == 3:
            client_name = "live_client/"
        
        client_config = "/configure_"+str(i)+".json"
        log_folder = params["output_folder"]+"/R"+str(run)+params["current_folder"]+log_folder_name+"/"+client_name

        # create the file output folder structure
        if not os.path.exists(log_folder):
            os.makedirs(log_folder)
        params["client_name"] = client_name
        params["client_config"] = client_config

        # call each client from within its output folder
        if i == 2:
            modify_dict(params["dic"], i, run, **params)
            temp_host.cmd("cd " + log_folder+"../../")
            cmd = GODASH_VOD_BIN + " --config " + \
                params["output_folder"]+"/R" + \
                str(run)+params["current_folder"]+config_folder_name+client_config
            sleep(2)
            temp_host.cmd(cmd + " &")
            processes.append(temp_host)
        
        elif i == 3:
            modify_dict(params["dic"], i, run, **params)
            temp_host.cmd("cd " + log_folder+"../../")
            cmd = GODASH_LLL_BIN + " --config " + \
                params["output_folder"]+"/R" + \
                str(run)+params["current_folder"]+config_folder_name+client_config
            sleep(2)
            temp_host.cmd(cmd + " &")
            processes.append(temp_host)

        client_type = "VoD" if i == 2 else "Live"
        print(f"Started {client_type} video client ID {str(i)}")

    return processes

def start_voip_clients(server_host, client_host, num, subfolder, run):
    voip_s1 = client_host.popen(
        "ITGRecv -l %s/recv_%d_log_R%d" % (subfolder, num, run))
    print("starting sending VoIP")
    server_host.popen("ITGSend voipclients -l sender_log_file1")

def genstats_voip_clients(server_host, client_host, num, subfolder, run, time_stamp):
    # Define file paths
    input_file = "%s/recv_%d_log_R%d" % (subfolder, num, run)
    
    # Define the output file for the time-series statistics
    stats_output_file = "%s/%s_stats_%d_log_R%d" % (subfolder, time_stamp[1:], num, run)
    
    # Define the output file for the standard summary report
    summ_file = "%s/%s_summ_%d_log_R%d" % (subfolder, time_stamp[1:], num, run)
    
    # Define the interval in milliseconds for the time-series statistics
    # You can change this value to whatever interval you need (e.g., 1000 for 1 second)
    interval_ms = 1000
    
    # Generate the standard summary report using the '>' redirect
    # This keeps the original functionality of generating a single summary.
    # Note: The 'out_file' variable was not used in the original code, so I've removed it.
    client_host.cmd("ITGDec %s > %s" % (input_file, summ_file))

    # Generate the time-series statistics using the '-c' option
    # This command creates a file with a new line for each interval_ms
    # It prints all average metrics (bitrate, delay, jitter, packet loss)
    client_host.cmd("ITGDec %s -c %d %s &" % (input_file, interval_ms, stats_output_file))

    # Clean up the raw log and temporary files
    # Note: Using popen for 'rm' is good practice for non-blocking execution, but a simple
    # 'cmd' call works too if the script is not time-sensitive at this point.
    client_host.popen("rm %s" % (input_file))
    client_host.popen("rm sender_log_file1")
    client_host.popen("rm voipclients")

def prepare_voip_clients(num_voip, host, dur):
    ip_address = host.cmdPrint(
        "ifconfig %s-eth0 | grep inet | awk '{print $2}' | sed 's/addr://'" % host.name).split()[0]
    with open("voipclients", "w+") as myfile:
        for i in range(num_voip):
            # currently hardcoded G.711
            myfile.write("-a %s -t %d -rp %d VoIP -x G.711.2 -h RTP -VAD\n" %
                         (ip_address, dur, 10001+i))

def gather_router_metrics(net, node_name, interface_name, duration, interval, folder):
    print("Starting collecting router stats")
    node = net.getNodeByName(node_name)
    output_filepath = os.path.join(folder, "router.log")
    
    # The new bash command moves the 'sleep' to the beginning of the loop.
    # This guarantees that the timestamp and tc output are collected
    # before the loop checks to see if it should terminate.
    cmd = (
        f'START_TIME=$(date +%s); '
        f'END_TIME=$((START_TIME + {duration})); '
        f'while [ $(date +%s) -lt $END_TIME ]; do '
        f'    sleep {interval}; '
        f'    echo "$(date +%s%3N)"; '
        f'    tc -s -d qdisc show dev {interface_name}; '
        f'    echo ""; '
        f'done > {output_filepath} & '
    )
    
    node.cmd(cmd)

class TwoSwitchTopo(Topo):
    '''Two switches connected to n hosts (web+video+voip).'''

    def build(self, total_num_hosts=5):
        # creating server node
        serverHost = self.addHost('h1', ip='10.0.0.1/8', cpu=-1)
        if args.collaborative == "on":
            consulHost = self.addHost('c1', ip='10.0.0.2/8', cpu=-1)

        # create client nodes for video, web and voip
        for i in range(total_num_hosts-1):
            self.addHost('h%d' % (i+2), ip='10.0.0.%d/8' % (i+3), cpu=-1)

        # Create two switches
        s0 = self.addSwitch('s0')
        s1 = self.addSwitch('s1')

        # bottleneck link
        self.addLink('s1', 's0', bw=1000, delay=str(args.delay)+'ms')

        # add link between server and switch
        self.addLink('h1', 's1', bw=1000, delay='5ms')

        if args.collaborative == "on":
            s2 = self.addSwitch('s2')
            # add links for consul
            self.addLink('c1', 's2', bw=1000, delay='5ms')
            self.addLink('s2', 's0', bw=1000, delay='5ms')

        # add links between hosts and a switch s1
        for i in range(total_num_hosts-1):
            self.addLink('h%d' % (i+2), 's0', bw=1000, delay='5ms')
        
        # create client and server nodes for bulk transfer
        self.addHost('bs', ip='10.0.1.0/8')
        self.addHost('bc', ip='10.0.1.1/8')
        self.addLink('bc', 's0', bw=1000, delay='5ms')
        self.addLink('bs', 's1', bw=1000, delay='5ms')

        # create server for LLL
        self.addHost('ls', ip="10.0.2.0/8", delay="5ms", cpu=-1)
        self.addLink('ls', 's1', bw=1000, delay='5ms')

def check_prerequisites():
    """Fail early with a clear message instead of silently starting nothing."""
    required = {"goDASH VoD player (run `make`)": GODASH_VOD_BIN,
                "goDASH live player (run `make`)": GODASH_LLL_BIN,
                "aioquic venv (run ./install.sh)": AIOQUIC_PYTHON}
    if args.transport_mode == "quic" and args.serverType == "WSGI":
        required["proxygen hq server (run ./install.sh proxygen)"] = HQ_BIN
    missing = [f"  {what}: {path}" for what, path in required.items() if not os.path.isfile(path)]
    if missing:
        print("\n**** Missing prerequisites ****")
        print("\n".join(missing))
        sys.exit(1)


def run_testbed():
    "Create network and run experiment"
    check_prerequisites()

    # lets start to check on the script arguements:
    if args.serverType != "ASGI" and args.serverType != "WSGI":
        print("\n**** Incorrect Web Server has been choosen ****")
        sys.exit(0)

    print("preparing config files for goDASH")
    # read goDASH config file
    cwd = os.getcwd()
    config_direct = cwd + "/config"
    config_file = config_direct+"/configure.json"
    # create a dictionary from config file
    _dict = create_dict(config_file)
    test_dict = create_dict_from_json(config_file)

    # create log and config folder locations
    output_folder = cwd+output_folder_name
    



    print("starting mininet ....")

    if int(args.voipclients) > 0:
        num_voip = 1
    else:
        num_voip = 0
    if int(args.bulkclients) > 0:
        bulk_server = 1
    else:
        bulk_server = 0
    total_num_hosts = int(args.videoclients) + num_voip + int(args.bulkclients) + bulk_server + 1
    print("Total number of nodes: " + str(total_num_hosts))
    print("Breakdown:")
    print("#VoD clients = 1")
    print("#Live clients = 1") 
    print("#VoIP clients = 1")
    print("#Bulk clients = 1")
    print("#VoD server (h1) = 1")
    print("#Live server (ls) = 1")
    print("#Bulk Server = 1")

    # for each run
    for run in range(1, 1+int(args.numruns)):
        trace_files = ["traces/" + f for f in listdir("traces/") if isfile(join("traces/", f))]
        # for each trace file
        for trace_file in trace_files:
                # FIXED: Create current_folder early like in the original working version
            current_folder = "/" + datetime.datetime.now().strftime('%Y-%m-%d-%H-%M-%S')
            topo = TwoSwitchTopo(total_num_hosts=total_num_hosts)
            net = Mininet(controller=Controller, link=TCLink, topo=topo)
            net.start()

            # get voip client host (always last host)
            voip_host = net.getNodeByName('h%d' % (total_num_hosts))
            # leaverage D-ITG capabilites
            prepare_voip_clients(int(args.voipclients), voip_host,
                                 1000*int(args.duration))

            # wait for 5 seconds
            sleep(5)
            dumpNodeConnections(net.hosts)

            serverHost = net.getNodeByName('h1')
            lllhost = net.getNodeByName('ls')
            ip_address_sh = serverHost.cmdPrint(
                "ifconfig %s-eth0 | grep inet | awk '{print $2}' | sed 's/addr://'" % serverHost.name).split()[0]

            # start consul
            if args.collaborative == "on":
                consul = net.getNodeByName('c1')
                #consul.cmd("consul -force-leave")
                print("starting consul")
                ttt = consul.cmd(
                    "consul agent -dev -client 10.0.0.2 > ./output/consul_log.out &")
                sleep(5)

            # stop the apache server
            serverHost.cmd("sudo systemctl stop apache2.service")
            lllhost.cmd("sudo systemctl stop apache2.service")

            # check to see if Caddy/Example or Hypercorn is being used
            if args.serverType == "WSGI":
                print("Calling WSGI Server...", end=" ")
                if args.transport_mode == "quic":
                    tt = serverHost.cmd(
                        "sudo setcap CAP_NET_BIND_SERVICE=+eip /usr/bin/caddy")
                    print(tt)
                    if args.cliBoolean == "off":
                        print("- QUIC enabled...")
                        # FIXED: Create the qlog path with proper structure like original
                        qlog_path = output_folder + "/R" + str(run) + current_folder + "/qlog"
                        qlog_path_lll = output_folder + "/R" + str(run) + current_folder + "/qloglll"
                        if not os.path.exists(qlog_path):
                            os.makedirs(qlog_path)
                        if not os.path.exists(qlog_path_lll):
                            os.makedirs(qlog_path_lll)
                        # run quic-go server
                        # tt2 = serverHost.cmd(
                        #     'QLOGDIR=' + qlog_path + ' ' +
                        #     'QUIC_GO_LOG_LEVEL=info ' +
                        #     'caddy start --config ' +
                        #     './caddy-config/TestbedTCP/CaddyFilev2QUIC ' +
                        #     '--adapter caddyfile')
                        tt2 = serverHost.cmd(f"{HQ_BIN} --qlogger_path={qlog_path} --static_root=/var/www/html --cert={GODASH_VOD_CERT_DIR}/cert.pem  --key={GODASH_VOD_CERT_DIR}/key.pem --port=4444 --congestion={str(args.ccalgorithm)} --pacing=true --httpversion=3.0 --host=www.godashbed.org --pretty_json=false &")
                        print(tt2)
                        lllhost.cmd(f"{HQ_BIN} --qlogger_path={qlog_path_lll} --static_root=/var/www/html --cert={GODASH_LLL_CERT_DIR}/cert.pem  --key={GODASH_LLL_CERT_DIR}/key.pem --port=4444 --congestion={str(args.ccalgorithm)} --pacing=true --httpversion=3.0 --host=www.godashbed2.org --pretty_json=false &")

                elif args.transport_mode == "tcp":
                    tt = serverHost.cmd(
                        "sudo setcap CAP_NET_BIND_SERVICE=+eip caddy")
                    if args.cliBoolean == "off":
                        print("- TCP HTTPS enabled...")
                        tt2 = serverHost.cmd(
                            'caddy start --config ' +
                            './caddy-config/TestbedTCP/CaddyFilev2TCP ' +
                            '--adapter caddyfile')

            elif args.serverType == "ASGI":
                print("Calling Simple HTTP Server...", end=" ")
                if args.cliBoolean == "off":
                    if args.transport_mode == "tcp":
                        if "https" in urls[0]:
                            print("- HTTPS not supported, please use HTTP URLs or WSGI server")
                            clean_up(voip_host)
                            sys.exit(1)
                        else:
                            print("- TCP HTTP enabled on port 8080...")
                            # Start simple HTTP server
                            tt = serverHost.cmd("cd /var/www/html && python3 -m http.server 8080 > server.log 2>&1 &")
                            sleep(3)  # Give server time to start
                            
                            # Verify server started
                            check = serverHost.cmd("netstat -tlnp | grep ':8080'")
                            if ":8080" in check:
                                print("✓ Server started successfully on port 8080")
                            else:
                                print("✗ ERROR: Server failed to start!")
                                print("Check server.log for details")
                                sys.exit(1)

            sleep(3)

            # get ip address of server host
            s1 = net.getNodeByName('s1')
            s0 = net.getNodeByName('s0')

            print("Load bw values from trace: " + trace_file)
            # ===== MODIFIED: Now captures both bw_a and full_df =====
            if ".csv" in trace_file:
                bw_a, full_df = readCsvThr(trace_file)
            # ===== END MODIFIED =====

            if str(args.aqmalgorithm) == "pfifo":
                print("Setting fifo queueing discipline")
                getVersion = subprocess.Popen("bash tc_fifo.sh %s %d" % ("s1-eth1", args.bw_net), shell=True, stdout=subprocess.PIPE).stdout

            elif str(args.aqmalgorithm) == "red":
                print("Setting red queueing discipline")
                getVersion = subprocess.Popen("bash tc_red.sh %s %d" % ("s1-eth1", args.bw_net), shell=True, stdout=subprocess.PIPE).stdout

            elif str(args.aqmalgorithm)=="codel":
                print("Setting codel queueing discipline")
                getVersion = subprocess.Popen("bash tc_codel.sh %s %d" % ("s1-eth1", args.bw_net), shell=True, stdout=subprocess.PIPE).stdout
                print(getVersion)
            
            else:
                print("You did not enter a valid AQM algorithm.")

            for intf in s0.intfList()[2:]:
                getVersion2 = subprocess.Popen("bash tc_delay.sh %s %d" % (
                    intf.name, 10), shell=True, stdout=subprocess.PIPE).stdout
            sleep(5)

            # - config
            config_folder = output_folder+"/R" + \
                str(run)+current_folder+config_folder_name

            # create the output folder structure
            if not os.path.exists(config_folder):
                os.makedirs(config_folder)

            print('output_folder: ' + output_folder)
            print('current folder: ' + current_folder)

            #save trace filename into a file named trace_type.txt
            trace_type_file = os.path.join(output_folder + "/R" + str(run) + current_folder, "trace_type.txt")
            with open(trace_type_file, 'w') as f:
                f.write(os.path.basename(trace_file))

            # ===== MODIFIED: Create path for the bandwidth trace CSV output =====
            bw_trace_csv_path = os.path.join(output_folder + "/R" + str(run) + current_folder, "bandwidth_trace_with_timestamps.csv")
            print(f"Bandwidth trace will be saved to: {bw_trace_csv_path}")
            # ===== END MODIFIED =====

            gather_router_metrics(net, "s1", "s1-eth1", int(args.duration), 0.001, output_folder+'/R'+str(run)+current_folder)

            subfolder = output_folder+'/R'+str(run)+current_folder+'/voip/'
            if not os.path.exists(subfolder):
                os.system("mkdir -p %s" % subfolder)
            # start voip clients
            start_voip_clients(serverHost, voip_host,  int(
                args.voipclients), subfolder, run)

            # start the video clients and save as an array of processes
            processes = start_video_clients(args.videoclients, test_dict['adapt'], net, run, num_clients=total_num_hosts,
                                            output_folder=output_folder, current_folder=current_folder, config_folder=config_folder, dic=test_dict, cwd=cwd)
        
            # start bulk server and client
            bs = net.getNodeByName("bs")
            bc = net.getNodeByName("bc")


            qlog_output_dir = output_folder + '/R' + str(run) + current_folder

            a = bs.cmd(f"{AIOQUIC_PYTHON} {AIOQUIC_DIR}/examples/http3_server.py --certificate {AIOQUIC_DIR}/tests/ssl_cert.pem --private-key {AIOQUIC_DIR}/tests/ssl_key.pem --quic-log {qlog_output_dir} &")

            sleep(0.1)
            a = bc.cmd(f"{AIOQUIC_PYTHON} {AIOQUIC_DIR}/examples/http3_client.py --insecure https://10.0.1.0:4433/bulk_file.bin --output-dir {qlog_output_dir}&")


            

            if args.cliBoolean == "on":
                CLI(net)

            # ===== MODIFIED: Pass full_df and output path to ThrottleLink =====
            # start throttling the link
            tl = ThrottleLink()
            t = Thread(target=tl.run, args=(bw_a, full_df, bw_trace_csv_path))
            t.start()
            # ===== END MODIFIED =====
            # check if the video clients have completed
            vc = threading.Thread(target=video_clients_completed(processes), daemon=True)
            vc.start()
            #  once completed, stop the throttling
            tl.terminate()

            sleep(100)
            print("simulation finished: cleaning")

            genstats_voip_clients(serverHost, voip_host,  int(args.voipclients), subfolder, run, current_folder)
            sleep(10)
            # reset the system network
            os.system("tc class change dev s1-eth1 parent 1:0 classid 1:1 htb rate %fkbit ceil %fkbit" % (10000, 10000))
            net.stop()
            if args.transport_mode == "tcp" and args.serverType == "WSGI":
                Popen("pgrep -f caddy | xargs kill -9", shell=True).wait()
                caddy_s1 = serverHost.popen("rm ./output/caddy_access.log")
            if args.transport_mode == "quic" and args.serverType == "WSGI":
                Popen("pgrep -f example | xargs kill -9", shell=True).wait()
            if args.collaborative == "on":
                # lets stop consul
                os.system("killall -9 consul")
            # the experiment runs as root: hand this run's folder back to the
            # normal user right away, so ds_gen.py works even if a later run
            # is interrupted
            make_output_writable(output_folder + '/R' + str(run) + current_folder)


def make_output_writable(path):
    "Make files written by root readable and writable for everyone."
    if os.path.exists(path):
        os.system('chmod -R a+rwX "%s"' % path)


if __name__ == '__main__':
    os.system("mn -c")
    setLogLevel('output')
    try:
        run_testbed()
    finally:
        make_output_writable("output")
