"""Emit invented packets for the checked-in fictional protocol only."""
from datetime import datetime,timedelta
import json
from pathlib import Path

from sociolab.observation_protocol import (
    freeze_observation_protocol, observation_packet_template, read_study_json,
)


def main():
    protocol=read_study_json(Path(__file__).with_name("fictional.protocol.json"))
    if (protocol["origin"]!="synthetic" or protocol["study_id"]!="fictional-task-pilot" or
            len(protocol["actors"])!=4 or len(protocol["waves"])!=4):
        raise ValueError("this builder is only for the registered fictional example")
    frozen=freeze_observation_protocol(protocol)
    mutual={(0,1),(1,0),(2,3),(3,2)}
    cycle={(0,1),(1,2),(2,3),(3,0)}
    edges=(mutual,cycle,cycle,mutual)
    levels=([1,2,4,5],[2,None,5,4],[3,2,4,1],[4,5,2,1])
    packets=[]
    for i,wave in enumerate(protocol["waves"]):
        for stream in ("relation","behavior"):
            packet=observation_packet_template(frozen,stream=stream,wave_id=wave["wave_id"])
            packet["actor_status"]=["PRESENT"]*4
            packet["received_at"]=(datetime.fromisoformat(wave["observed_at"].replace("Z","+00:00"))+
                timedelta(hours=1)).isoformat().replace("+00:00","Z")
            packet["source_revision"]=f"fictional-{stream}-{i}"
            if stream=="relation":
                packet["measurements"]=[[None if a==b else int((a,b) in edges[i])
                    for b in range(4)] for a in range(4)]
                if i==1:
                    packet["measurements"][0][1]=None
            else:
                packet["measurements"]=levels[i]
            packets.append(packet)
    print(json.dumps(packets,sort_keys=True,indent=2,allow_nan=False))


if __name__=="__main__":
    main()
