#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Thu Apr 26 10:59:36 2018

@author: Fraser M Callaghan

Classes for building standardised imaging projects. 
Adapted for general use. 


"""


import os
import csv
import shutil
import datetime
import subprocess
from pathlib import Path
## 
from hurahura import mi_subject, miresearch_main, mi_utils
from hurahura.mi_config import MIResearch_config
import spydcmtk
from ngawari import fIO

# ====================================================================================================
#       HELPERS
# ====================================================================================================
nameUnknown = 'NAME-Unknown'
T1= "T1"
FLAIR = "FLAIR"
execution_host = 'mrphys'

def run_command(cmd):
    result = subprocess.run(cmd, shell=True, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return result.stdout


def is_on_execution_machine():
    host = os.uname()[1]
    return host == execution_host

# ====================================================================================================
#       ABSTRACT SUBJECT CLASS
# ====================================================================================================
class MELDSubject(mi_subject.AbstractSubject):
    """
    An abstract subject controlling most basic structure
    """
    def __init__(self, subjectNumber, 
                        dataRoot=MIResearch_config.data_root_dir,
                        subjectPrefix=MIResearch_config.subject_prefix) -> None:
        mi_subject.AbstractSubject.__init__(self, subjectNumber=subjectNumber,
                                            dataRoot=dataRoot,
                                            subjectPrefix=subjectPrefix)

        self.meld_input_data_dir = MIResearch_config.params['parameters'].get("meld_input_data_dir", None)
        self.sage_data_dir = MIResearch_config.params['parameters'].get("sage_data_dir", None)
        self.dicom_server_ip = MIResearch_config.params['parameters'].get("dicom_server_ip", None)
        self.physio_extract_bin = MIResearch_config.params['parameters'].get("physio_extract_binary", None)

    ### ----------------------------------------------------------------------------------------------------------------
    ### Pipeline methods
    ### ----------------------------------------------------------------------------------------------------------------
    

    def launch_MELDGraph(self, seNum_T1=None, seNum_Flair=None):
        if not is_on_execution_machine():
            print(f"ERROR must be on {execution_host}")
            return 1
        if seNum_T1 is None:
            seNum_T1 = self.findT1_auto()
        self._DICOMS_to_NII_T1(seNum_T1)
        if seNum_Flair is None:
            seNum_Flair = self.findFlair_auto()
        self._DICOMS_to_NII_FLAIR()
        # copy ID dir to meld input and queue job
        
    def publish_MELDGraph(self):
        ID = self.getID()


    ### ----------------------------------------------------------------------------------------------------------------
    ### Methods
    ### ----------------------------------------------------------------------------------------------------------------
    def getName_Date_str(self, INCLUDE_EXAMID=True):
        name = self.getName()
        name = name.replace(" ","_")
        name = name.replace("^","_")
        while "__" in name:
            name = name.replace("__","_")
        try:
            dbDate = self.getStudyDate()
            ss = f"{dbDate[2:4]}_{dbDate[4:6]}_{dbDate[6:8]}_{name}"
        except ValueError: # Likely from anonymised study
            ss = f"Scan_{name}" # Append 'Scan' incase name is empty
        if INCLUDE_EXAMID:
            dbExamID = self.getTagValue('StudyID')
            ss = f"{ss}_{str(dbExamID)}"
        return ss


    def getID(self):
        patID = self.getTagValue('PatientID')
        ID = f"ID{patID}"
        return ID


    def findT1_auto(self):
        seDir_dict = self.getDicomSeriesDir_Description("bravo")
        if len(seDir_dict) == 1:
            return list(seDir_dict.values())[0]
        return None


    def findFlair_auto(self):
        seDir_dict = self.getDicomSeriesDir_Description("flair")
        if len(seDir_dict) == 1:
            return list(seDir_dict.values())[0]
        return None


    def _getMELDInput(self):
        return self._getDir([self.getID()])
    
    def _getMELDInput_T1(self):
        return os.path.join(self._getMELDInput(), T1)

    def _getT1NII(self):
        return os.path.join(self._getMELDInput(), T1, f"{T1}.nii.gz")
    
    def _getMELDInput_Flair(self):
        return os.path.join(self._getMELDInput(), FLAIR)

    def _getFlairNII(self):
        return os.path.join(self._getMELDInput(), FLAIR, f"{FLAIR}.nii.gz")

    def _DICOMS_to_NII_T1(self, seNum):
        dicomDir = self.getDicomSeriesDir(seNum)
        dcmSeries = spydcmtk.dcmTK.DicomSeries.setFromDirectory(dicomDir)
        dcmSeries.writeToNII(self._getT1NII())

    def _DICOMS_to_NII_FLAIR(self, seNum):
        try:
            dicomDir = self.getDicomSeriesDir(seNum)
            dcmSeries = spydcmtk.dcmTK.DicomSeries.setFromDirectory(dicomDir)
            dcmSeries.writeToNII(self._getT1NII())
        except (OSError, ValueError):
            self.logger.warning(f"Error converting FLAIR series {seNum} to Nifti - skipping")

    def _isMELDGraph_complete(self):
        pass #TODO
        # read log or check PID (could be reassigned... )
        

    def _build_MELDGraph_execution_script(self):
        """
        Generate a Slurm execution script and submit it.

        Jobs with the same Slurm job name are executed sequentially
        using the singleton dependency.
        """


        # Generate Slurm job script
        script = f"""#!/bin/bash
                    #SBATCH --job-name=meld_docker_serial
                    #SBATCH --output={subject_dir}/slurm_%j.out
                    #SBATCH --error={subject_dir}/slurm_%j.err
                    #SBATCH --ntasks=1
                    #SBATCH --cpus-per-task=8
                    #SBATCH --mem=16G
                    #SBATCH --time=48:00:00

                    set -e

                    export DOCKER_USER="$(id -u):$(id -g)"

                    LOG="{log_file}"
                    PIDFILE="{pid_file}"
                    MELD_GRAPH_DIR="{meld_graph_dir}"
                    SUBJECT_ID="{subject_id}"

                    echo "=== $(date -Is) subject=${{SUBJECT_ID}} DOCKER_USER=${{DOCKER_USER}} SLURM_JOB_ID=${{SLURM_JOB_ID}} ===" >> "$LOG"

                    # Record the actual Docker execution process PID
                    echo $$ > "$PIDFILE"

                    cd "$MELD_GRAPH_DIR"

                    docker compose run --rm meld_graph \\
                        python scripts/new_patient_pipeline/new_pt_pipeline.py \\
                        -id "$SUBJECT_ID" >> "$LOG" 2>&1

                    STATUS=$?

                    rm -f "$PIDFILE"

                    exit $STATUS
        """

    def _submit_MELDGraph(self):

        subject_dir = Path(meld_data_root) / "input" / subject_id
        subject_dir.mkdir(parents=True, exist_ok=True)

        log_file = subject_dir / "meld_pipeline.log"
        pid_file = subject_dir / "meld_pipeline.pid"
        job_script = subject_dir / "run_docker.sh"
        
        job_script.write_text(script)
        job_script.chmod(0o755)

        # Submit to Slurm
        cmd = [
            "sbatch",
            "--parsable",
            "--dependency=singleton",
        ]

        if partition:
            cmd.extend(["--partition", partition])

        cmd.append(str(job_script))

        result = subprocess.run(
            cmd,
            check=True,
            capture_output=True,
            text=True,
        )

        job_id = result.stdout.strip()

        print(f"Submitted subject: {subject_id}")
        print(f"Slurm job ID:      {job_id}")
        print(f"Execution script:  {job_script}")
        print(f"Pipeline log:      {log_file}")

        return job_id


    ### ----------------------------------------------------------------------------------------------------------------
    ### SEND TO DICOM SERVER
    ### ----------------------------------------------------------------------------------------------------------------
    def sendDirectoryToAutorthanc(self, directoryToSend):
        """Send a directory of DICOMS to ZfMRF instance of AUTORTHANC. 
        Uses opensource package pourewa to connect and upload images to AUTORTHANC


        Args:
            directoryToSend (str): directory of DICOMS to send (e.g. your post-processed images)

        Raises:
            RuntimeError: If failure for the call to pourewa

        Requires: 
            self.dicom_server_ip: Should be set in conf file and read

        Returns:
            int: 0 for success, otherwise 1
        """
        if self.dicom_server_ip is not None:
            if len(os.listdir(directoryToSend)) > 0:
                cmd = f"pourewa -u {self.dicom_server_ip} -l {directoryToSend}"

                self.logger.info(f"Uploading {self.subjID} to autorthanc")
                try:
                    self.logger.debug(f"Upload command: {cmd}")
                    result = subprocess.run(cmd, shell=True, check=True, capture_output=True, text=True)
                    self.logger.debug(f"Upload command output: {result.stdout}")
                    return 0
                except subprocess.CalledProcessError as e:
                    self.logger.error(f"Failed to upload to autorthanc: {e}")
                    self.logger.error(f"Command output: {e.stderr}")
                    raise RuntimeError("Failed to upload DICOMs to autorthanc server") from e
        else:
            self.logger.error(f"DICOM server IP is {self.dicom_server_ip}")
        return 1





 
    ### ----------------------------------------------------------------------------------------------------------------
    ### DTI / T1 - these are just examples for some basic functionality
    ### ----------------------------------------------------------------------------------------------------------------
    def hasFLAIR(self):
        descList = self.getDicomFoldersListStr(FULL=False)
        tf = ['flair' in i.lower() for i in descList]
        return any(tf)


    def hasT1(self):
        descList = self.getDicomFoldersListStr(FULL=False)
        tf = ['t1' in i.lower() for i in descList]
        return any(tf)
    

# ====================================================================================================
# ====================================================================================================


### ====================================================================================================================
#      MELD WRAP COMMAND LINE ACTIONS
### ====================================================================================================================
def meld_specific_actions(args):
    subjList = mi_subject.SubjectList([MIResearch_config.class_obj(sn, MIResearch_config.data_root_dir, MIResearch_config.subject_prefix) for sn in args.subjNList])
    if args.DEBUG: 
        for iSubj in subjList:
            iSubj.logger.setLevel("DEBUG")


    elif args.RUN:
        subjList.reduceToExist()
        for iSubj in subjList:
            try:
                iSubj.copySpectraToStudy()
            except Exception as e:
                iSubj.logger.exception(f"Error copying spectra to study for {iSubj}")
                continue

    elif args.status:
        subjList.reduceToExist()
        for iSubj in subjList:
            try:
                tags = iSubj.getMetaDict()
                tags.pop("Series")
                for ikey in sorted(tags.keys()):
                    print(f"{ikey} = {tags[ikey]}")
                print("")
            except Exception as e:
                continue


### ====================================================================================================================
### ====================================================================================================================


### ====================================================================================================================
#       ARGS SETUP
### ====================================================================================================================
def getArgGroup():
    groupMeld = miresearch_main.ParentAP.add_argument_group('MELD-WRAP Actions')
    groupMeld.add_argument('-RUN', dest='RUN', help='Run a subject through MELD Graph pipeline', action='store_true')
    groupMeld.add_argument('-status', dest='status', help='Print status for given subjects', action='store_true')
    return groupMeld
    ##

def main():
    getArgGroup()
    ##
    miresearch_main.main(extra_runActions=[meld_specific_actions], class_obj=MELDSubject)


# S T A R T
if __name__ == '__main__':
    main()