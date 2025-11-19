import os
import unittest
import vtk, qt, ctk, slicer
from slicer.ScriptedLoadableModule import *
import logging
import numpy as np
import importlib

_DEPENDENCIES_INITIALIZED = False


def _ensure_dependencies_installed():
  global _DEPENDENCIES_INITIALIZED
  if _DEPENDENCIES_INITIALIZED:
    return

  required_packages = {
    "imaris_ims_file_reader.ims": "imaris-ims-file-reader",
    "h5py": "h5py",
  }

  missing_packages = []
  for module_name, pip_name in required_packages.items():
    try:
      importlib.import_module(module_name)
    except ImportError:
      missing_packages.append(pip_name)

  if missing_packages:
    slicer.util.showStatusMessage(
      f"Installing Python packages: {' '.join(missing_packages)}", 5000
    )
    try:
      slicer.util.pip_install(' '.join(missing_packages))
    except Exception as install_error:
      slicer.util.errorDisplay(
        "Failed to install required Python packages: "
        + ' '.join(missing_packages)
        + f"\n{install_error}"
      )
      raise

  for module_name in required_packages.keys():
    importlib.import_module(module_name)

  _DEPENDENCIES_INITIALIZED = True


_ensure_dependencies_installed()
from imaris_ims_file_reader.ims import ims
import h5py

#
# ImarisReader
#

class ImarisReader(ScriptedLoadableModule):
  """Uses ScriptedLoadableModule base class, available at:
  https://github.com/Slicer/Slicer/blob/master/Base/Python/slicer/ScriptedLoadableModule.py
  """

  def __init__(self, parent):
    ScriptedLoadableModule.__init__(self, parent)
    self.parent.title = "Imaris Reader"
    self.parent.categories = ["IO"]
    self.parent.dependencies = []
    self.parent.contributors = ["Murat Maga (UW)"]
    self.parent.helpText = """
This module loads multichannel image data from Imaris (.ims) HDF5 files,
allowing resolution selection and automatically detecting voxel spacing.
"""
    self.parent.helpText += self.getDefaultModuleDocumentationLink()
    self.parent.acknowledgementText = """
This file was developed by Murat Maga, University of Washington.
"""

#
# ImarisReaderWidget
#

class ImarisReaderWidget(ScriptedLoadableModuleWidget, slicer.util.VTKObservationMixin):
  """Uses ScriptedLoadableModuleWidget base class, available at:
  https://github.com/Slicer/Slicer/blob/master/Base/Python/slicer/ScriptedLoadableModule.py
  """

  def setup(self):
    ScriptedLoadableModuleWidget.setup(self)

    #
    # File Input Area
    #
    fileInputCollapsibleButton = ctk.ctkCollapsibleButton()
    fileInputCollapsibleButton.text = "File Input"
    self.layout.addWidget(fileInputCollapsibleButton)
    fileInputFormLayout = qt.QFormLayout(fileInputCollapsibleButton)

    # Input File Selector
    self.inputFileSelector = ctk.ctkPathLineEdit()
    self.inputFileSelector.toolTip = "Pick the input Imaris (.ims) file."
    fileInputFormLayout.addRow("Imaris File: ", self.inputFileSelector)

    # Resolution Selection Dropdown
    self.resolutionSelector = qt.QComboBox()
    self.resolutionSelector.toolTip = "Select the resolution level to load. Lower resolutions are faster."
    self.resolutionSelector.enabled = False
    fileInputFormLayout.addRow("Resolution:", self.resolutionSelector)

    #
    # Options Area
    #
    optionsCollapsibleButton = ctk.ctkCollapsibleButton()
    optionsCollapsibleButton.text = "Options"
    self.layout.addWidget(optionsCollapsibleButton)
    optionsFormLayout = qt.QFormLayout(optionsCollapsibleButton)

    # Split Channels Checkbox
    self.splitChannelsCheckBox = qt.QCheckBox()
    self.splitChannelsCheckBox.checked = False
    self.splitChannelsCheckBox.toolTip = "Create individual scalar volumes for each channel in a folder hierarchy."
    optionsFormLayout.addRow("Split Channels:", self.splitChannelsCheckBox)

    #
    # Load Button
    #
    self.applyButton = qt.QPushButton("Load Volume")
    self.applyButton.toolTip = "Run the algorithm."
    self.applyButton.enabled = False
    self.layout.addWidget(self.applyButton)

    #
    # Other settings (optional screenshot)
    #
    self.enableScreenshotsFlagCheckBox = qt.QCheckBox()
    self.enableScreenshotsFlagCheckBox.checked = 0
    self.enableScreenshotsFlagCheckBox.setText("Enable Screenshots")
    self.layout.addWidget(self.enableScreenshotsFlagCheckBox)


    # connections
    self.applyButton.connect('clicked(bool)', self.onApplyButton)
    self.inputFileSelector.connect("currentPathChanged(QString)", self.onSelect)

    # Add vertical spacer
    self.layout.addStretch(1)

  def cleanup(self):
    pass

  def onSelect(self):
    """
    Called when a new file is selected. Populates the resolution dropdown.
    """
    self.applyButton.enabled = bool(self.inputFileSelector.currentPath)
    
    self.resolutionSelector.clear()
    if self.applyButton.enabled:
      try:
        logic = ImarisReaderLogic()
        resolutions = logic.get_resolution_levels(self.inputFileSelector.currentPath)
        
        # Populate resolutions dropdown with more descriptive names
        for i, res_info in enumerate(resolutions):
            # Display shape as X x Y x Z for user convenience
            self.resolutionSelector.addItem(f"Resolution {i} ({res_info['shape'][4]}x{res_info['shape'][3]}x{res_info['shape'][2]})")

        self.resolutionSelector.enabled = True
      except Exception as e:
        logging.error(f"Could not read resolutions from Imaris file: {e}")
        self.resolutionSelector.enabled = False
    else:
      self.resolutionSelector.enabled = False


  def onApplyButton(self):
    """
    Run processing when user clicks "Apply" button.
    """
    logic = ImarisReaderLogic()

    # Get values from the UI
    enableScreenshotsFlag = self.enableScreenshotsFlagCheckBox.checked
    splitChannels = self.splitChannelsCheckBox.checked
    filePath = self.inputFileSelector.currentPath
    selectedResolutionIndex = self.resolutionSelector.currentIndex

    if not filePath or not os.path.exists(filePath):
        slicer.util.errorDisplay("Please select a valid Imaris file.")
        return

    try:
        logic.run(filePath, enableScreenshotsFlag, selectedResolutionIndex, splitChannels)
        slicer.util.showStatusMessage(f"Successfully imported {filePath}", 3000)
    except Exception as e:
        slicer.util.errorDisplay("Failed to compute results: " + str(e))
        import traceback
        traceback.print_exc()

#
# ImarisReaderLogic
#

class ImarisReaderLogic(ScriptedLoadableModuleLogic):
  """This class should implement all the actual
  computation done by your module.
  """

  def get_resolution_levels(self, ims_filepath):
    """
    Uses the imaris-ims-file-reader library to get metadata for all resolution levels.
    """
    ims_file = ims(ims_filepath)
    resolutions = []
    
    # Get resolution levels from the ims object properties
    num_resolutions = ims_file.ResolutionLevels
    
    for level in range(num_resolutions):
        # Use the ims object's shape property to get full shape info
        # Shape is (TimePoints, Channels, Z, Y, X)
        resolutions.append({
            'level': level,
            'num_channels': ims_file.Channels,
            'num_timepoints': ims_file.TimePoints,
            'shape': ims_file.shape  # Full shape at resolution 0
        })
    
    return resolutions

  def add_image_as_volume_node(self, image_array, node_name, spacing, origin, is_vector=False, parent_folder=None):
    """
    Creates a new volume node, populates it, and sets its spacing and origin.
    For multichannel data, creates a vector volume node (RGBA).
    Optionally adds the node to a parent folder hierarchy.
    """
    if is_vector:
        v_node = slicer.mrmlScene.AddNewNodeByClass('vtkMRMLVectorVolumeNode')
    else:
        v_node = slicer.mrmlScene.AddNewNodeByClass('vtkMRMLScalarVolumeNode')
    
    v_node.SetName(node_name)
    
    slicer.util.updateVolumeFromArray(v_node, image_array)
    
    # Slicer expects spacing in (X, Y, Z) order
    v_node.SetSpacing(spacing)
    v_node.SetOrigin(origin)
    
    # Add to folder hierarchy if specified
    if parent_folder is not None:
        shNode = slicer.vtkMRMLSubjectHierarchyNode.GetSubjectHierarchyNode(slicer.mrmlScene)
        itemID = shNode.GetItemByDataNode(v_node)
        shNode.SetItemParent(itemID, parent_folder)
    
    return v_node

  def show_volume_in_slice_views(self, volume_node):
    """
    Makes the volume visible and centers it in all slice views.
    """
    # Set the volume as the background in slice views
    slicer.util.setSliceViewerLayers(background=volume_node)
    
    # Center the volume in slice views
    slicer.util.resetSliceViews()
    
    # Fit the slices to the volume
    layoutManager = slicer.app.layoutManager()
    for sliceViewName in layoutManager.sliceViewNames():
      sliceWidget = layoutManager.sliceWidget(sliceViewName)
      sliceWidget.sliceController().fitSliceToBackground()

  def takeScreenshot(self,name,description,type=-1):
    slicer.util.delayDisplay('Take screenshot %s\nPress OK to continue' % name)
    lm = slicer.app.layoutManager()
    widget = lm.viewport()
    qimage = ctk.ctkWidgetsUtils.grabWidget(widget)
    imageData = vtk.vtkImageData()
    slicer.qMRMLUtils().qImageToVImageData(qimage,imageData)
    annotationLogic = slicer.modules.annotations.logic()
    annotationLogic.CreateSnapShot(name, description, type, 1, imageData)

  def run(self, input_h5, enableScreenshots=False, resolutionLevelIndex=0, splitChannels=False):
    """
    Run the actual algorithm using the imaris-ims-file-reader library with pure numpy syntax.
    Loads multichannel images as RGBA volumes in Slicer.
    If splitChannels is True, creates individual scalar volumes for each channel in a folder hierarchy.
    """
    logging.info('Processing started')

    # Open the IMS file using the ims library
    ims_file = ims(input_h5)
    h5_file = ims_file.hf # Get the underlying h5py file object for metadata
    
    # Get basic properties from the ims object
    num_channels = ims_file.Channels
    num_timepoints = ims_file.TimePoints
    
    logging.info(f"IMS file properties:")
    logging.info(f"  Resolution Levels: {ims_file.ResolutionLevels}")
    logging.info(f"  Time Points: {num_timepoints}")
    logging.info(f"  Channels: {num_channels}")
    logging.info(f"  Shape (T, C, Z, Y, X): {ims_file.shape}")
    logging.info(f"  Data type: {ims_file.dtype}")
    
    # --- Extract spacing from metadata ---
    res_key = (resolutionLevelIndex, 0, 0, 'resolution')
    if res_key in ims_file.metaData:
        spacing_zyx = ims_file.metaData[res_key]
        # Slicer uses (X, Y, Z) order, so we need to reverse it
        spacing_xyz = (spacing_zyx[2], spacing_zyx[1], spacing_zyx[0])
    else:
        logging.warning(f"Could not find spacing for resolution {resolutionLevelIndex}, using (1, 1, 1)")
        spacing_xyz = (1.0, 1.0, 1.0)
    
    # --- Get Origin, defaulting to (0,0,0) ---
    origin_xyz = [0.0, 0.0, 0.0] 
    try:
        res0_group = h5_file['DataSet/ResolutionLevel 0/TimePoint 0/Channel 0']
        for item in res0_group.values():
            if isinstance(item, h5py.Dataset) and 'ExtMin' in item.attrs:
                ext_min_str = item.attrs['ExtMin']
                origin_xyz = np.fromstring(ext_min_str.tobytes().decode('utf-8'), sep=' ')
                break
    except Exception as e:
        logging.warning(f"Could not read origin from IMS file, defaulting to (0,0,0). Error: {e}")

    # --- Create folder structure if splitChannels is enabled ---
    parent_folder = None
    if splitChannels:
        # Get the base filename without extension
        base_filename = os.path.splitext(os.path.basename(input_h5))[0]
        folder_name = f"{base_filename}_res{resolutionLevelIndex}"
        
        # Create a folder in the Subject Hierarchy
        shNode = slicer.vtkMRMLSubjectHierarchyNode.GetSubjectHierarchyNode(slicer.mrmlScene)
        sceneItemID = shNode.GetSceneItemID()
        parent_folder = shNode.CreateFolderItem(sceneItemID, folder_name)
        logging.info(f"Created folder: {folder_name}")

    # --- Extract data at the specified resolution using pure numpy indexing ---
    # Using ims array indexing: ims_file[resolution, timepoint, channel, z, y, x]
    # For all channels at timepoint 0: ims_file[resolution, 0, :, :, :, :]
    # This returns shape (Channels, Z, Y, X)
    
    timepoint = 0  # Use first timepoint
    
    logging.info(f"Extracting data at resolution {resolutionLevelIndex}, timepoint {timepoint}")
    
    # Extract all channels at once using numpy slicing
    # Syntax: ims_file[resolution, timepoint, :, :, :, :]
    all_channels_data = ims_file[resolutionLevelIndex, timepoint, :, :, :, :]
    
    # Handle dimensionality: ensure we always have 4D array (C, Z, Y, X)
    # For single channel, the ims library may return 3D array (Z, Y, X) instead of (1, Z, Y, X)
    if all_channels_data.ndim == 3:
        # Add channel dimension for single channel data
        all_channels_data = np.expand_dims(all_channels_data, axis=0)
        logging.info(f"Added channel dimension to single-channel data")
    
    logging.info(f"Extracted data shape (C, Z, Y, X): {all_channels_data.shape}")
    
    first_volume_node = None
    
    if splitChannels:
        # Split channels mode - create individual scalar volumes for each channel
        logging.info(f"Split Channels mode: Creating {num_channels} individual scalar volumes")
        for ch_idx in range(num_channels):
            # Extract individual channel using numpy slicing
            # Syntax: ims_file[resolution, timepoint, channel_index, :, :, :]
            channel_data_zyx = ims_file[resolutionLevelIndex, timepoint, ch_idx, :, :, :]
            
            node_name = f"Channel_{ch_idx}"
            v_node = self.add_image_as_volume_node(channel_data_zyx, node_name, spacing_xyz, origin_xyz, 
                                         is_vector=False, parent_folder=parent_folder)
            if first_volume_node is None:
                first_volume_node = v_node
            logging.info(f"Created scalar volume for channel {ch_idx}: {node_name}")
    
    else:
        # Normal mode - create RGBA or scalar volumes based on channel count
        if num_channels == 1:
            # Single channel - create scalar volume
            channel_data_zyx = all_channels_data[0, :, :, :]  # Remove channel dimension
            node_name = f"IMS_Volume_res{resolutionLevelIndex}"
            first_volume_node = self.add_image_as_volume_node(channel_data_zyx, node_name, spacing_xyz, origin_xyz, is_vector=False)
            logging.info(f"Created scalar volume: {node_name}")
            
        elif num_channels <= 4:
            # Multi-channel (2-4 channels) - create vector volume
            # Slicer vector volumes expect shape (Z, Y, X, Components)
            # We need to transpose from (C, Z, Y, X) to (Z, Y, X, C)
            vector_data = np.transpose(all_channels_data, (1, 2, 3, 0))
            
            logging.info(f"Original data type: {vector_data.dtype}, range: [{vector_data.min()}, {vector_data.max()}]")
            
            # Preserve original data type - no conversion to uint8
            # Keep only the actual channels, don't add alpha channel
            node_name = f"IMS_Volume_res{resolutionLevelIndex}"
            first_volume_node = self.add_image_as_volume_node(vector_data, node_name, spacing_xyz, origin_xyz, is_vector=True)
            logging.info(f"Created vector volume: {node_name} with {num_channels} channels, original data type: {vector_data.dtype}")
            
        else:
            # More than 4 channels - create individual scalar volumes for each channel
            logging.info(f"Creating {num_channels} individual scalar volumes (>4 channels)")
            for ch_idx in range(num_channels):
                # Extract individual channel using numpy slicing
                # Syntax: ims_file[resolution, timepoint, channel_index, :, :, :]
                channel_data_zyx = ims_file[resolutionLevelIndex, timepoint, ch_idx, :, :, :]
                
                node_name = f"IMS_Channel{ch_idx}_res{resolutionLevelIndex}"
                v_node = self.add_image_as_volume_node(channel_data_zyx, node_name, spacing_xyz, origin_xyz, is_vector=False)
                if first_volume_node is None:
                    first_volume_node = v_node
                logging.info(f"Created scalar volume for channel {ch_idx}: {node_name}")

    if enableScreenshots:
      self.takeScreenshot('ImarisReader-Start','MyScreenshot',-1)

    # Show the first loaded volume in slice views
    if first_volume_node is not None:
      self.show_volume_in_slice_views(first_volume_node)
      logging.info(f"Centered and displayed volume in slice views: {first_volume_node.GetName()}")

    logging.info('Processing completed')
    return True


class ImarisReaderTest(ScriptedLoadableModuleTest):
  """
  This is the test case for your scripted module.
  """
  def setUp(self):
    slicer.mrmlScene.Clear(0)

  def runTest(self):
    self.setUp()
    self.test_ImarisReader1()

  def test_ImarisReader1(self):
    self.delayDisplay("Starting the test")
    import SampleData
    SampleData.downloadFromURL(
        nodeNames='FA',
        fileNames='FA.nrrd',
        uris='http://slicer.kitware.com/midas3/download?items=5767',
        checksums='SHA256:12d1fba4f2e1f1a843f0757366f28c3f3e1a8bb38836f0de2a32bb1cd476560')
    self.delayDisplay('Finished with download and loading')
    volumeNode = slicer.util.getNode(pattern="FA")
    logic = ImarisReaderLogic()
    # hasImageData is not a part of the logic anymore, so we just check if a node was created
    self.assertIsNotNone(volumeNode)
    self.delayDisplay('Test passed!')

