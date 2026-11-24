## Guidelines for creating export scripts ( LoRa Alliance format )
Export script that will make it possible to export the configuration of a fleet on 
in a standard format, enabling it to be reimported later. 

## Purpose
The objective is to create a collection of scripts capable of using the Chirpstack API to export the information required to reimport a fleet into another Chirpstack instance, or potentially into another LNS instance, based on a standardized format defined by the LoRa Alliance. 

The scripts created are written in Python. 

## Input
To work, the script will need 
- an API key with at least read access to ChirpStack, and therefore to the tenants that must be exported.
- the URL of the ChirpStack instance to be exported.
- The API can be either the gRPC API or the REST API of ChirpStack. Both APIs must be supported. By default, the gRPC API is used, but the REST API can be selected via an option. 

User can select export of:
- all accessible tenants
- a specific tenant, by providing its UUID.
- a specific application, providing its UUID.
- a specific device, providing its DEVEUI.
- a list of devices, by providing their DEVEUIs.

The user can specify an export directory using an option, for example `-o`. If it is not specified, the current directory is used by default.


## Source of data
The Chirpstack REST API documentation is available here https://console.helium-iot.xyz/rest-api/
The Chirpstack gRPC API client is available here https://pypi.org/project/chirpstack-api/

### IMPORTANT
To export data, only read endpoints must be used. Delete, PUT, or POST endpoints must never be used. 

## Output format
The `YAML` directory contains file formats, or more precisely YAML file descriptors, expected for exporting information.

Not all of these files will necessarily be populated by the scripts, because some information may not be accessible through the API. In that case, you will need to indicate this in another analysis element that I will provide.

Otherwise, the YAML files describe the expected structure of the information. You will also find a `PPTX` file that presents the YAML schemas. This may also help you understand how it works.

The script must therefore generate, as output, a set of YAML files corresponding to the requested exports and the required formats. 

## Understanding data organization in Chirpstack. 

- A tenant is a set of applications, and applications contain a set of devices. 
- A device is defined by credentials, starting with a DevEUI, then a JoinEUI, which may sometimes be called AppEUI. JoinEUI and AppEUI refer to the same thing. 
- A device family has common characteristics, so a device is linked to a family of characteristics. This family of characteristics is called a **device profile**. 
- For example, the way a device authenticates on the network, OTAA or ABP, is defined in the device profile.
- A device also has session characteristics, including the DevAddr, the network session key. 
- In Chirpstack, an application also defines how data is integrated and, therefore, how it is transformed or where it is sent when received. This is called an integration. 
- In ChirpStack, it is possible to transform the received data into JSON format. This is usually done through a script that is part of the device profile concept. 

## Export script

The objective is to create a set of Python scripts to export this information.

Later, I will also need to import the same information. Therefore, where relevant, design some scripts so they can be reused for both export and import purposes.

Avoid creating scripts that are too large or too long. If some features can be separated and reused, place them in separate script files called by the main script.

Level-2 scripts must be placed in a subdirectory named `sub`.

## Synthesis

In addition to implementing the Python script that performs the export and formats the data as YAML, I want you to create a summary report of the implementation, named `synthesis.md`. For each YAML file, this report must indicate which source you used to populate the data.

Also provide the list of all structures that cannot be completed using the APIs. Finally, indicate all elements for which you were uncertain or encountered blockers.

If, during the implementation, there are concepts that you cannot cross-check or retrieve, do not hesitate to ask me questions. 

Create a DOC.md file with all technical details of the source data, target data, transformation made and scripts used.

## Implementation Status

Scripts have been implemented in this directory. See `DOC.md` for full technical details
and `synthesis.md` for the LoRa Alliance field mapping analysis.

**Files created:**
- `export_la.py` – Main script (run with `python3 export_la.py --help`)
- `sub/api_client.py` – Abstract base class and data models
- `sub/api_rest.py` – REST API client
- `sub/api_grpc.py` – gRPC API client (requires `pip install chirpstack-api grpcio`)
- `sub/mapper.py` – ChirpStack → LoRa Alliance data mapping
- `sub/writer.py` – YAML file writer

**Quick start:**
```bash
pip install requests pyyaml
python3 export_la.py --server https://console.helium-iot.xyz --api-key <key> --rest -o ./output
```


## Improve export script

The export script must report its progress as it runs. 

In the output directory, it must create an `export.md` file indicating, for each concept found, whether it was exported successfully or whether an error occurred, including the details of that error.


## Import script

Once this is done, you can move on to the import script.

Pass the directory containing the collection of YAML files to the import script. The script must be used with an API key that has write permissions in order to import the data into another ShapeStack instance, whose base URL is passed as a parameter. 

The coding rules are the same: there is an `import_la.py` script in the current directory, and the required sub-scripts are located in `sub`. 

The script must progressively indicate the imports being performed, along with the different concepts being imported.

If possible, the script will create a tenant and the corresponding elements. This behavior must be controlled by a parameter.

In the most common case, a parameter specifies the UUID of the tenant into which the different information will be imported. The import process will generally start by creating the device profiles, then the applications, and finally the devices. 

Import issues must be reported and clearly readable in a report generated during the import process.

The script should create an `import.md` file in the directory containing the source files. This file should provide a status for each concept, indicating whether it was imported successfully or whether an error occurred. If an error occurred, the report must include the corresponding error details.

It should be possible to import only selected devices from the full structure, including when that structure contains multiple tenants. For example, the user should be able to choose a list of devices or an application via its UID, if this is consistent and if the information still exists in the source files, which I am not sure about.

Please summarize whether this is possible. In any case, it must be possible to import one or more specific devices. In that case, the application UID where they should be imported must be passed as a parameter.

Let me know if you cannot find the application trace needed to recreate it when importing a tenant. In that case, I will see how to handle it.

Complete the `synthesis.md` file by indicating the potential issues related to importing data when information has been lost during these exports.

If the tenant is not specified, it is probably because the API key is specific to a tenant. In that case, this can be verified through the API, and it is not necessary to specify a tenant UUID for the import. 

If multiple tenants can be accessed, then `tenant UID` if no `tenant UID` is provided, a warning must indicate whether a new `tenant UID` should be created or whether the parameter is missing, user must answer to continue.



# Guidelines for creating export scripts ( Chirpstack native )

Start by thoroughly understanding all the elements and begin with an initial reflection phase to determine the best approach and the right technical choices Do not hesitate to ask me questions. Then, you can move on to the implementation.


I now want you to apply the same import/export principle, but this time using scripts named `import_cs.py` and `export_cs.py`.

Overall, the guidelines are the same. The difference is that we are no longer trying to be compatible with the LoRa Alliance format. Instead, we want to be much more exhaustive regarding the information that can be exported and imported. As before, we must be able to export or import an entire tenant, but also simply re-import devices or export devices.

The main difference is that we must preserve the ChirpStack structure. When handling a tenant, we must first find all device profiles within that tenant. They must all be exported, and we must make sure to preserve their names.

Of course, the IDs will change, but we must ensure that everything is correctly re-linked afterward. Similarly, in a device profile, for example, there is the entire codec section. This section must be exportable and re-importable, which is entirely possible.

Then there is the integration-related section: the integrations within applications, and more generally everything application-specific. This must also be exported and re-imported.

All of this must be preserved so that everything works correctly. The goal is to have a complete export and re-import process that works reliably.

For the intermediate file structure, I like the folder-based organization we used previously.

However, we do not necessarily have to use YAML. If you think YAML is the most efficient option, we can use it. Otherwise, JSON could also work. What could be interesting is to use a format that supports a specification allowing us to validate the generated syntax and ensure there are no issues. If we choose such a format, we should also generate all files required to validate that syntax.

If you have questions because some information is missing, let me know.


# Common Guideline 

## test export

Here is an API key you can use on https://console.helium-iot.xyz This API key is read-only. For your tests, you can use it to retrieve information and verify that what you want works. This page explains how to use the API (REST & gRPC) or this service : https://github.com/disk91/helium-chirpstack-community/wiki/API-Access

API key you can use for testing, never hardcode this key in your scripts, it will be revoked after your work.

eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJhdWQiOiJjaGlycHN0YWNrIiwiaXNzIjoiY2hpcnBzdGFjayIsInN1YiI6IjAxNDA5NjkxLTVjMTItNDZmOS1iYjA5LTUzYWFmODlhNGM0ZCIsInR5cCI6ImtleSJ9.0vGH_MhaBhJn2UTxI4S6E7Suq4HscTJ34s1NXvsRAqU

**Note:** This key returned HTTP 401 during implementation. If the key has expired, generate a new
read-only API key from the ChirpStack UI (Tenant → API Keys → Add API Key).
If the key is tenant-scoped (not global), use `--tenant <tenant_uuid>` to avoid listing all tenants.

## test import

For the import, you can connect to the instance named `https://byog.heyiot.xyz`. Here is an API key that gives you write permissions.

eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJhdWQiOiJjaGlycHN0YWNrIiwiaXNzIjoiY2hpcnBzdGFjayIsInN1YiI6IjljNDQ3MjcwLWZhYjQtNGU0ZC1iMDMwLWRkOThmNTU4YjgzYiIsInR5cCI6ImtleSJ9.c9afCc_pH4bzxAC6CAIXYu-QKVDpH_sWxYewiGxqqxg

The API endpoint are the same as for the export.
The API keys allows to access a single tenant.


## User Manual

Add a `README.md` file containing the user manual for import and export, with a few examples. Keep it concise and effective. 

## Misc

Please test your scripts.
