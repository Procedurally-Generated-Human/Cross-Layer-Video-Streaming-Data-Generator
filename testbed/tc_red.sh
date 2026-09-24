dev=$1
rate=$2Mbit

function add_qdisc {
    echo $dev
    tc qdisc del dev $dev root
    echo qdisc removed

    # add qdisc to s0-eth1/s0-eth2 with htb and default class 1:1
    tc qdisc add dev $dev root handle 1: htb default 1 r2q 100
    echo qdisc added
    # create class 1:1 and limit rate to 6Mbit
    tc class add dev $dev parent 1: classid 1:1 htb rate $rate ceil $rate
    echo classes created

    # Add RED AQM with the calculated parameters
    tc qdisc add dev $dev parent 1:1 handle 2: red limit 1500000 min 450000 max 1350000 avpkt 1500 burst 500 adaptive bandwidth 20Mbit

}


add_qdisc